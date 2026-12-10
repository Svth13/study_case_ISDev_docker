"""Микросервис сокращения URL (Short URL): хранение ссылок в SQLite.

Файл БД лежит в директории DATA_DIR (в контейнере — /app/data),
которая подключается как именованный Docker-том, поэтому ссылки
переживают перезапуск контейнера.
"""

import os
import secrets
import sqlite3
import string
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field, field_validator

# В контейнере DATA_DIR=/app/data задан в Dockerfile (VOLUME /app/data).
DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
DB_PATH = DATA_DIR / "shorturl.db"

# Необязательная переменная: внешний базовый адрес сервиса
# (например, https://my.host), если он отличается от адреса запроса.
BASE_URL = os.getenv("BASE_URL")

SHORT_ID_LENGTH = 6
ALPHABET = string.ascii_letters + string.digits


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
            CREATE TABLE IF NOT EXISTS urls (
                short_id   TEXT PRIMARY KEY,
                full_url   TEXT NOT NULL,
                created_at TEXT NOT NULL,
                clicks     INTEGER NOT NULL DEFAULT 0
            )
            """
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Short URL Service",
    description=(
        "Микросервис сокращения ссылок. Данные хранятся в SQLite "
        "(файл shorturl.db в директории, подключённой как Docker-том). "
        "Интерактивная документация: /docs"
    ),
    version="1.0.0",
    lifespan=lifespan,
)


class ShortenRequest(BaseModel):
    """Тело запроса: {"url": "https://..."}."""

    url: str = Field(..., min_length=1, examples=["https://example.com/very/long/path?with=params"])

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        value = value.strip()
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Ожидается полный URL, начинающийся с http:// или https://")
        return value


class ShortenResponse(BaseModel):
    short_id: str
    short_url: str
    full_url: str


class LinkStats(BaseModel):
    short_id: str
    full_url: str
    created_at: str
    clicks: int


def fetch_link(short_id: str) -> sqlite3.Row:
    with get_db() as db:
        row = db.execute("SELECT * FROM urls WHERE short_id = ?", (short_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Короткая ссылка не найдена")
    return row


def generate_short_id(db: sqlite3.Connection) -> str:
    """Случайный короткий идентификатор, гарантированно уникальный в БД."""
    for _ in range(10):
        candidate = "".join(secrets.choice(ALPHABET) for _ in range(SHORT_ID_LENGTH))
        if db.execute("SELECT 1 FROM urls WHERE short_id = ?", (candidate,)).fetchone() is None:
            return candidate
    raise HTTPException(status_code=500, detail="Не удалось сгенерировать уникальный short_id")


@app.get("/", summary="Информация о сервисе", tags=["service"])
def root():
    return {
        "service": "Short URL",
        "docs": "/docs",
        "usage": {
            "create": "POST /shorten {\"url\": \"https://...\"}",
            "redirect": "GET /{short_id}",
            "stats": "GET /stats/{short_id}",
        },
    }


@app.get("/health", summary="Проверка живости сервиса", tags=["service"])
def health():
    return {"status": "ok"}


@app.post(
    "/shorten",
    response_model=ShortenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создать короткую ссылку",
    tags=["links"],
)
def shorten(payload: ShortenRequest, request: Request):
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with get_db() as db:
        short_id = generate_short_id(db)
        db.execute(
            "INSERT INTO urls (short_id, full_url, created_at, clicks) VALUES (?, ?, ?, 0)",
            (short_id, payload.url, created_at),
        )
    base = (BASE_URL or str(request.base_url)).rstrip("/")
    return ShortenResponse(
        short_id=short_id,
        short_url=f"{base}/{short_id}",
        full_url=payload.url,
    )


# Маршрут /stats/{short_id} объявлен ДО catch-all /{short_id}.
@app.get(
    "/stats/{short_id}",
    response_model=LinkStats,
    summary="Информация о ссылке (JSON)",
    tags=["links"],
)
def link_stats(short_id: str, download: bool = False):
    """Возвращает JSON с полным URL, датой создания и числом переходов.

    С параметром ?download=true ответ отдаётся как скачиваемый JSON-файл
    (заголовок Content-Disposition: attachment).
    """
    row = fetch_link(short_id)
    data = LinkStats(
        short_id=row["short_id"],
        full_url=row["full_url"],
        created_at=row["created_at"],
        clicks=row["clicks"],
    )
    if download:
        return JSONResponse(
            content=data.model_dump(),
            headers={"Content-Disposition": f'attachment; filename="{short_id}.json"'},
        )
    return data


@app.get(
    "/{short_id}",
    summary="Перенаправить по короткому идентификатору",
    tags=["links"],
    responses={307: {"description": "Редирект на полный URL"}, 404: {"description": "Ссылка не найдена"}},
)
def redirect_to_url(short_id: str):
    row = fetch_link(short_id)
    with get_db() as db:
        db.execute("UPDATE urls SET clicks = clicks + 1 WHERE short_id = ?", (short_id,))
    return RedirectResponse(url=row["full_url"], status_code=status.HTTP_307_TEMPORARY_REDIRECT)
