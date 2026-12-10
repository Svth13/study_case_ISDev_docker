"""ToDo-микросервис: CRUD-операции для списка задач, хранение в SQLite.

Файл БД лежит в директории DATA_DIR (в контейнере — /app/data),
которая подключается как именованный Docker-том, поэтому данные
переживают перезапуск контейнера.
"""

import os
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Response, status
from pydantic import BaseModel, Field

# В контейнере DATA_DIR=/app/data задан в Dockerfile (VOLUME /app/data).
# Локально по умолчанию используется папка ./data рядом с приложением.
DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
DB_PATH = DATA_DIR / "todo.db"


@contextmanager
def get_db():
    """Отдельное соединение SQLite на каждый запрос — просто и потокобезопасно."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Создаёт таблицу перед запуском сервиса, если она не существует."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with get_db() as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS items (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                title       TEXT    NOT NULL,
                description TEXT,
                completed   INTEGER NOT NULL DEFAULT 0
            )
            """
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="ToDo Service",
    description=(
        "CRUD-микросервис списка задач. Данные хранятся в SQLite "
        "(файл todo.db в директории, подключённой как Docker-том). "
        "Интерактивная документация: /docs"
    ),
    version="1.0.0",
    lifespan=lifespan,
)


class ItemCreate(BaseModel):
    """Тело запроса при создании задачи."""

    title: str = Field(..., min_length=1, max_length=200, examples=["Купить молоко"])
    description: Optional[str] = Field(None, examples=["2 литра, в магазине у дома"])
    completed: bool = Field(False, examples=[False])


class ItemUpdate(BaseModel):
    """Тело запроса при обновлении: обновляются только переданные поля."""

    title: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    completed: Optional[bool] = None


class Item(BaseModel):
    """Задача, возвращаемая API."""

    id: int
    title: str
    description: Optional[str] = None
    completed: bool


def row_to_item(row: sqlite3.Row) -> Item:
    return Item(
        id=row["id"],
        title=row["title"],
        description=row["description"],
        completed=bool(row["completed"]),
    )


def fetch_item(item_id: int) -> Item:
    with get_db() as db:
        row = db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    return row_to_item(row)


@app.get("/health", summary="Проверка живости сервиса", tags=["service"])
def health():
    return {"status": "ok"}


@app.post(
    "/items",
    response_model=Item,
    status_code=status.HTTP_201_CREATED,
    summary="Создать задачу",
    tags=["items"],
)
def create_item(payload: ItemCreate):
    with get_db() as db:
        cursor = db.execute(
            "INSERT INTO items (title, description, completed) VALUES (?, ?, ?)",
            (payload.title, payload.description, int(payload.completed)),
        )
        new_id = cursor.lastrowid
    return fetch_item(new_id)


@app.get("/items", response_model=list[Item], summary="Список всех задач", tags=["items"])
def list_items():
    with get_db() as db:
        rows = db.execute("SELECT * FROM items ORDER BY id").fetchall()
    return [row_to_item(row) for row in rows]


@app.get("/items/{item_id}", response_model=Item, summary="Получить задачу по ID", tags=["items"])
def get_item(item_id: int):
    return fetch_item(item_id)


@app.put("/items/{item_id}", response_model=Item, summary="Обновить задачу по ID", tags=["items"])
def update_item(item_id: int, payload: ItemUpdate):
    fetch_item(item_id)  # вернёт 404, если задачи нет
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=400, detail="Передайте хотя бы одно поле для обновления")
    if "completed" in fields and fields["completed"] is not None:
        fields["completed"] = int(fields["completed"])
    # Имена колонок берутся только из фиксированного набора полей модели,
    # значения передаются параметрами — SQL-инъекция невозможна.
    assignments = ", ".join(f"{name} = ?" for name in fields)
    with get_db() as db:
        db.execute(
            f"UPDATE items SET {assignments} WHERE id = ?",
            (*fields.values(), item_id),
        )
    return fetch_item(item_id)


@app.delete(
    "/items/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить задачу",
    tags=["items"],
)
def delete_item(item_id: int):
    fetch_item(item_id)  # вернёт 404, если задачи нет
    with get_db() as db:
        db.execute("DELETE FROM items WHERE id = ?", (item_id,))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
