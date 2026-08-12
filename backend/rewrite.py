"""
Переписывание новости под выбранное настроение с помощью AI +
автоматическая проверка того, что факты (числа, даты, имена, места,
цитаты) не были искажены.

Как контролируется сохранение фактов (см. также README):
1. Промпт к модели явно требует не менять факты, а только тон/стиль,
   и запрещает добавлять несуществующие детали.
2. До и после рерайта мы регэксом извлекаем "факты" из оригинала:
   числа (включая %, суммы, годы), даты, слова в кавычках (цитаты)
   и слова с заглавной буквы длиной >1 (имена, места, организации).
3. Проверяем, что каждое число/цитата из оригинала встречается и в
   переписанном тексте. Если что-то пропало — это явно помечается
   в интерфейсе как "требует проверки", вместо того чтобы притвориться,
   что всё хорошо.
"""

import json
import os
import re
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import get_connection  # noqa: E402

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

AI_BASE_URL = os.getenv("AI_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_MODEL = os.getenv("AI_MODEL", "deepseek/deepseek-chat-v3.1:free")

MOODS = {
    "joyful": "радостно и с энтузиазмом, будто это отличный повод для позитивных эмоций",
    "sad": "грустно и с сожалением, с оттенком печали",
    "neutral": "сухо, сдержанно и нейтрально — как в обычной информационной сводке",
    "ironic": "иронично, с лёгким сарказмом и подтекстом",
    "dramatic": "драматично и напряжённо, будто описывается судьбоносное событие",
}


SYSTEM_PROMPT = (
    "Ты — редактор, который переписывает новости в другом эмоциональном тоне. "
    "СТРОГО ЗАПРЕЩЕНО: менять, добавлять или удалять любые факты — имена людей, "
    "названия организаций и мест, числа, даты, суммы, проценты и цитаты. "
    "Ты можешь менять только стиль, тон, лексику и эмоциональную окраску текста. "
    "Не добавляй информацию, которой нет в оригинале. Не сокращай факты. "
    "Ответь только переписанным текстом, без пояснений и без кавычек вокруг всего ответа."
)


# ---------------------------------------------------------------------------
# Извлечение и проверка фактов
# ---------------------------------------------------------------------------

NUMBER_RE = re.compile(r"\d[\d\s.,]*\d|\d+")
QUOTE_RE = re.compile(r"[«\"“]([^»\"”]{3,80})[»\"”]")
PROPER_NOUN_RE = re.compile(r"(?<!^)\b[А-ЯA-Z][а-яa-zА-Яё-]{2,}\b")

# Частые слова, которые пишутся с большой буквы просто потому, что стоят
# в начале предложения, а не потому, что это имя/название. Исключаем их,
# чтобы не заваливать проверку ложными "фактами".
COMMON_SENTENCE_STARTERS = {
    "Однако", "Также", "Кроме", "Затем", "Далее", "Поэтому", "Это",
    "Все", "Всё", "Как", "Что", "Ну", "Итак", "Тем", "После", "Перед",
    "При", "Для", "Если", "Но", "И", "А", "В", "На", "По", "От", "До",
    "Из", "К", "С", "У",
}


def extract_facts(text: str) -> dict:
    numbers = [n.strip() for n in NUMBER_RE.findall(text) if n.strip()]
    quotes = [q.strip() for q in QUOTE_RE.findall(text)]
    proper_nouns = sorted(
        w for w in set(PROPER_NOUN_RE.findall(text)) if w not in COMMON_SENTENCE_STARTERS
    )
    return {
        "numbers": sorted(set(numbers)),
        "quotes": quotes,
        "proper_nouns": proper_nouns,
    }


def check_facts_preserved(original_text: str, rewritten_text: str) -> tuple[bool, list[str]]:
    """Возвращает (все_факты_на_месте, список_пропавших_фактов)."""
    original_facts = extract_facts(original_text)
    missing = []

    # Числа и цитаты обязаны сохраниться буквально — это самое строгое требование.
    for number in original_facts["numbers"]:
        if number not in rewritten_text:
            missing.append(f"число: {number}")

    for quote in original_facts["quotes"]:
        if quote not in rewritten_text:
            missing.append(f"цитата: «{quote}»")

    # Имена собственные могут склоняться по падежам, поэтому сверяем мягче —
    # по первым 4 символам слова (общий корень для рус. словоформ).
    rewritten_stems = {w[:4].lower() for w in PROPER_NOUN_RE.findall(rewritten_text)}
    for noun in original_facts["proper_nouns"]:
        if noun[:4].lower() not in rewritten_stems:
            missing.append(f"имя/название: {noun}")

    return (len(missing) == 0, missing)


# ---------------------------------------------------------------------------
# Вызов AI
# ---------------------------------------------------------------------------


class AINotConfigured(Exception):
    pass


def call_ai(original_text: str, mood_key: str) -> str:
    if not AI_API_KEY:
        raise AINotConfigured(
            "AI_API_KEY не задан в .env — рерайт недоступен."
        )

    api_key = AI_API_KEY.strip()

    if not api_key.isascii():
        raise RuntimeError(
            "AI_API_KEY содержит недопустимые не-ASCII символы. "
            "Создайте новый ключ и вставьте его в .env одной строкой."
        )

    mood_description = MOODS.get(mood_key, MOODS["neutral"])

    user_prompt = (
        f"Перепиши следующую новость в тоне: {mood_description}.\n\n"
        f"Оригинальный текст новости:\n{original_text}"
    )

    payload = {
        "model": AI_MODEL.strip(),
        "messages": [
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": user_prompt,
            },
        ],
        "temperature": 0.7,
    }

    try:
        response = httpx.post(
            f"{AI_BASE_URL}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json=payload,
            timeout=60.0,
        )
    except httpx.RequestError as exc:
        raise RuntimeError(
            f"Не удалось подключиться к AI API: {exc}"
        ) from exc

    if response.status_code >= 400:
        try:
            error_data = response.json()
        except ValueError:
            error_data = response.text[:1000]

        raise RuntimeError(
            f"AI API вернул HTTP {response.status_code}: {error_data}"
        )

    try:
        data = response.json()
        rewritten_text = data["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(
            f"AI API вернул неожиданный ответ: {response.text[:1000]}"
        ) from exc

    if not isinstance(rewritten_text, str) or not rewritten_text.strip():
        raise RuntimeError("AI API вернул пустой текст рерайта.")

    return rewritten_text.strip()



# ---------------------------------------------------------------------------
# Оркестрация с кэшем в БД
# ---------------------------------------------------------------------------


def get_rewrite(news_id: int, mood_key: str) -> dict:
    if mood_key not in MOODS:
        raise ValueError(f"Неизвестное настроение: {mood_key}")

    conn = get_connection()
    news_row = conn.execute("SELECT * FROM news WHERE id = ?", (news_id,)).fetchone()
    if news_row is None:
        conn.close()
        raise ValueError(f"Новость id={news_id} не найдена")

    cached = conn.execute(
        "SELECT * FROM rewrites WHERE news_id = ? AND mood = ?",
        (news_id, mood_key),
    ).fetchone()

    if cached:
        conn.close()
        return {
            "mood": mood_key,
            "rewritten_text": cached["rewritten_text"],
            "facts_ok": bool(cached["facts_ok"]),
            "missing_facts": json.loads(cached["missing_facts"]),
            "cached": True,
        }

    rewritten_text = call_ai(news_row["original_text"], mood_key)
    facts_ok, missing_facts = check_facts_preserved(news_row["original_text"], rewritten_text)

    conn.execute(
        """
        INSERT INTO rewrites (news_id, mood, rewritten_text, facts_ok, missing_facts)
        VALUES (?, ?, ?, ?, ?)
        """,
        (news_id, mood_key, rewritten_text, int(facts_ok), json.dumps(missing_facts, ensure_ascii=False)),
    )
    conn.commit()
    conn.close()

    return {
        "mood": mood_key,
        "rewritten_text": rewritten_text,
        "facts_ok": facts_ok,
        "missing_facts": missing_facts,
        "cached": False,
    }
