import logging
import re
import time
from collections import defaultdict

from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session, SQLModel, select

from database import engine, get_session
from db import execute, init_db, query
from models import Product

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="Ceramics Production API")

# Крок 17: CORS лише для власних адрес
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Крок 18: заголовки безпеки
@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.url.path not in ("/docs", "/redoc", "/openapi.json"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'"
        )
    return response


# Крок 19: обмеження частоти запитів (30 на хвилину з однієї адреси)
REQUESTS: dict[str, list[float]] = defaultdict(list)
LIMIT = 30
WINDOW = 60


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    if request.url.path.startswith("/api"):
        ip = request.client.host if request.client else "unknown"
        now = time.time()
        recent = [t for t in REQUESTS[ip] if now - t < WINDOW]
        if len(recent) >= LIMIT:
            REQUESTS[ip] = recent
            return JSONResponse(
                status_code=429,
                content={"detail": "Забагато запитів, спробуйте за хвилину"},
            )
        recent.append(now)
        REQUESTS[ip] = recent
    return await call_next(request)


# Крок 20: коротка відповідь замість трасування стека
@app.exception_handler(Exception)
async def internal_error_handler(request: Request, exc: Exception):
    logger.exception("Необроблена помилка")
    return JSONResponse(
        status_code=500, content={"detail": "Внутрішня помилка сервера"}
    )


@app.on_event("startup")
def startup():
    SQLModel.metadata.create_all(engine)
    init_db()


# БАЗА


@app.get("/products/", response_model=list[Product])
def get_products(session: Session = Depends(get_session)):  # noqa: B008
    return session.exec(select(Product)).all()


@app.get("/products/{product_id}", response_model=Product)
def get_product(product_id: int, session: Session = Depends(get_session)):  # noqa: B008
    product = session.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Виріб не знайдено")
    return product


@app.post("/products/", response_model=Product)
def create_product(product: Product, session: Session = Depends(get_session)):  # noqa: B008
    if product.sku and not re.match(r"^SKU-\d{4}$", product.sku):
        raise HTTPException(
            status_code=400,
            detail="Невірний формат SKU. Повинно бути у форматі SKU-XXXX.",
        )

    session.add(product)
    session.commit()
    session.refresh(product)
    return product


@app.put("/products/{product_id}", response_model=Product)
def update_product(
    product_id: int, updated_product: Product, session: Session = Depends(get_session)
):  # noqa: B008
    if updated_product.sku and not re.match(r"^SKU-\d{4}$", updated_product.sku):
        raise HTTPException(
            status_code=400,
            detail="Невірний формат SKU. Повинно бути у форматі SKU-XXXX.",
        )

    db_product = session.get(Product, product_id)
    if not db_product:
        raise HTTPException(status_code=404, detail="Виріб не знайдено")

    db_product.name = updated_product.name
    db_product.sku = updated_product.sku
    db_product.price = updated_product.price
    db_product.stock_quantity = updated_product.stock_quantity
    db_product.category_id = updated_product.category_id

    session.add(db_product)
    session.commit()
    session.refresh(db_product)
    return db_product


@app.delete("/products/{product_id}")
def delete_product(product_id: int, session: Session = Depends(get_session)):  # noqa: B008
    product = session.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Виріб не знайдено")

    session.delete(product)
    session.commit()
    return {"message": f"Виріб з ID {product_id} успішно видалено"}


# СТОРІНКА (SQLite, лаба №7)


def current_user(request: Request) -> str:
    return request.headers.get("X-User", "anonymous")


def validate_item(data: dict) -> str | None:
    title, type_ = data.get("title"), data.get("type")
    year, price = data.get("year"), data.get("price")
    purpose, is_typical = data.get("purpose"), data.get("isTypical")

    if not isinstance(title, str) or not title.strip() or len(title) > 100:
        return "Назва обов'язкова, до 100 символів"
    if not isinstance(type_, str) or not type_.strip() or len(type_) > 50:
        return "Тип обов'язковий, до 50 символів"
    if isinstance(year, bool) or not isinstance(year, int):
        return "Рік має бути цілим числом"
    if not 1900 <= year <= 2026:
        return "Рік: від 1900 до 2026"
    if isinstance(price, bool) or not isinstance(price, (int, float)):
        return "Ціна має бути числом"
    if not 0 < price <= 1_000_000:
        return "Ціна: більше 0 і не більше 1 000 000"
    if purpose not in ("побутове", "декоративне", "технічне"):
        return "Призначення: побутове, декоративне або технічне"
    if not isinstance(is_typical, bool):
        return "isTypical має бути true або false"
    # Крок 14 (XSS): відхиляємо кутові дужки
    if any(ch in text for text in (title, type_) for ch in "<>"):
        return "Недопустимі символи в тексті"
    return None


@app.get("/api/items", tags=["Сторінка"])
def list_items():
    return query("SELECT * FROM items")


@app.post("/api/items", status_code=201, tags=["Сторінка"])
def add_item(request: Request, payload: dict = Body(...)):  # noqa: B008
    error = validate_item(payload)  # крок 13
    if error:
        raise HTTPException(status_code=400, detail=error)

    # Крок 15: поля перелічені явно, зайві з тіла ігноруються
    new_id, _ = execute(
        "INSERT INTO items (title, type, year, price, purpose, isTypical, owner) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            payload["title"].strip(),
            payload["type"].strip(),
            payload["year"],
            payload["price"],
            payload["purpose"],
            1 if payload["isTypical"] else 0,
            current_user(request),
        ),
    )
    return query("SELECT * FROM items WHERE id = ?", (new_id,))[0]


@app.delete("/api/items/{item_id}", tags=["Сторінка"])
def remove_item(item_id: int, request: Request):
    rows = query("SELECT * FROM items WHERE id = ?", (item_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Запис не знайдено")
    # Крок 16: контроль доступу
    if rows[0]["owner"] != current_user(request):
        raise HTTPException(
            status_code=403, detail="Немає прав на видалення цього запису"
        )
    execute("DELETE FROM items WHERE id = ?", (item_id,))
    return {"ok": True}


@app.get("/api/search", tags=["Сторінка"])
def search_items(q: str = ""):
    # Крок 12: параметризований запит
    return query("SELECT * FROM items WHERE title LIKE ?", ("%" + q + "%",))


app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")