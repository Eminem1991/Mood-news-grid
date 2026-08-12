"""
Получение реальных новостей из открытых RSS-лент и сохранение в SQLite.

Никакого AI на этом шаге не используется — просто скачиваем и чистим
оригинальный текст, как есть, без единого изменения. Именно этот текст
дальше будет считаться "источником правды" при проверке фактов.

Запуск:
    python backend/fetch_news.py
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

import feedparser
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import get_connection, init_db  # noqa: E402

# Открытые RSS-ленты (без ключей, без авторизации).
SOURCES = [
    ("Meduza", "https://meduza.io/rss/all"),
    ("РБК", "https://rssexport.rbc.ru/rbcnews/news/30/full.rss"),
    ("Forbes", "https://www.forbes.ru/newrss.xml"),
    ("BBC News", "https://feeds.bbci.co.uk/news/rss.xml"),
    ("Habr", "https://habr.com/ru/rss/all/all/"),
]

MAX_PER_SOURCE = 12


def clean_html(raw_html: str) -> str:
    """Убирает HTML-теги и лишние пробелы, не трогая сам текст."""
    if not raw_html:
        return ""
    text = BeautifulSoup(raw_html, "html.parser").get_text(separator=" ")
    return " ".join(text.split()).strip()


def normalize_date(entry) -> str:
    for key in ("published_parsed", "updated_parsed"):
        value = entry.get(key)
        if value:
            return datetime(*value[:6], tzinfo=timezone.utc).isoformat()
    return datetime.now(timezone.utc).isoformat()


def fetch_source(name: str, url: str) -> list[dict]:
    feed = feedparser.parse(url)
    items = []
    for entry in feed.entries[:MAX_PER_SOURCE]:
        title = clean_html(entry.get("title", "")).strip()
        summary = clean_html(entry.get("summary", "") or entry.get("description", ""))
        link = entry.get("link", "").strip()

        if not title or not link:
            continue

        # Если в описании почти нет текста, используем заголовок как факт-базу,
        # но новость всё равно сохраняем — источник и ссылка на оригинал важнее.
        original_text = summary if len(summary) >= 20 else title

        items.append(
            {
                "title": title,
                "original_text": original_text,
                "source_name": name,
                "source_url": link,
                "published_at": normalize_date(entry),
            }
        )
    return items


def save_items(items: list[dict]) -> int:
    conn = get_connection()
    saved = 0
    for item in items:
        try:
            conn.execute(
                """
                INSERT INTO news (title, original_text, source_name, source_url, published_at)
                VALUES (:title, :original_text, :source_name, :source_url, :published_at)
                """,
                item,
            )
            saved += 1
        except Exception:
            # UNIQUE(source_url) — новость уже была сохранена раньше, пропускаем.
            continue
    conn.commit()
    conn.close()
    return saved


def main() -> None:
    init_db()
    total_fetched = 0
    total_saved = 0

    for name, url in SOURCES:
        try:
            items = fetch_source(name, url)
        except Exception as exc:
            print(f"[!] Не удалось получить {name} ({url}): {exc}")
            continue

        saved = save_items(items)
        total_fetched += len(items)
        total_saved += saved
        print(f"[{name}] получено: {len(items)}, новых сохранено: {saved}")

    print(f"\nИтого получено: {total_fetched}, новых сохранено в базу: {total_saved}")


if __name__ == "__main__":
    main()
