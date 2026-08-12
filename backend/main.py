"""
FastAPI-приложение: отдаёт список новостей, оригинал новости и её
переписанную версию под выбранное настроение. Также раздаёт статику
фронтенда (frontend/).
"""

import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import get_connection, init_db  # noqa: E402
from rewrite import AINotConfigured, MOODS, get_rewrite  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

app = FastAPI(title="News Mood")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    init_db()


@app.get("/api/moods")
def list_moods():
    return [{"key": key, "label": label} for key, label in MOODS.items()]


@app.get("/api/news")
def list_news():
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT id, title, source_name, source_url, published_at
        FROM news
        ORDER BY published_at DESC
        """
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


@app.get("/api/news/{news_id}")
def get_news(news_id: int):
    conn = get_connection()
    row = conn.execute("SELECT * FROM news WHERE id = ?", (news_id,)).fetchone()
    conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="Новость не найдена")
    return dict(row)


@app.get("/api/news/{news_id}/rewrite")
def rewrite_news(news_id: int, mood: str = "neutral"):
    try:
        return get_rewrite(news_id, mood)
    except AINotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# Раздача фронтенда как статики (после API-роутов, чтобы не перекрывать их)
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
