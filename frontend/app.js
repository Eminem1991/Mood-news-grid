const API = "/api";

let moods = [];
let currentMood = "neutral";
let currentNewsId = null;

const grid = document.getElementById("news-grid");
const moodSwitcher = document.getElementById("mood-switcher");

const modalOverlay = document.getElementById("modal-overlay");
const modalClose = document.getElementById("modal-close");
const modalTitle = document.getElementById("modal-title");
const modalSource = document.getElementById("modal-source");
const modalLink = document.getElementById("modal-link");
const modalDate = document.getElementById("modal-date");
const modalOriginal = document.getElementById("modal-original");
const modalRewritten = document.getElementById("modal-rewritten");
const modalMoodName = document.getElementById("modal-mood-name");
const modalRewriteStatus = document.getElementById("modal-rewrite-status");
const modalFactsWarning = document.getElementById("modal-facts-warning");

const MOOD_LABELS = {
  joyful: "😊 Радостно",
  sad: "😔 Грустно",
  neutral: "😐 Нейтрально",
  ironic: "😏 Иронично",
  dramatic: "🎭 Драматично",
};

function moodLabelShort(key) {
  return MOOD_LABELS[key] || key || "Неизвестное настроение";
}

function formatDate(iso) {
  if (!iso) return "";

  const date = new Date(iso);

  if (Number.isNaN(date.getTime())) {
    return iso;
  }

  return date.toLocaleString("ru-RU", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function escapeHtml(value) {
  const div = document.createElement("div");
  div.textContent = value ?? "";
  return div.innerHTML;
}

async function readJsonResponse(response) {
  const text = await response.text();

  if (!text) {
    return {};
  }

  try {
    return JSON.parse(text);
  } catch {
    return {
      detail: text,
    };
  }
}

function getErrorMessage(data, fallback) {
  if (!data) {
    return fallback;
  }

  if (typeof data === "string") {
    return data;
  }

  if (typeof data.detail === "string") {
    return data.detail;
  }

  if (typeof data.message === "string") {
    return data.message;
  }

  return fallback;
}

async function loadMoods() {
  try {
    const response = await fetch(`${API}/moods`);
    const data = await readJsonResponse(response);

    if (!response.ok) {
      throw new Error(getErrorMessage(data, "Не удалось загрузить настроения."));
    }

    moods = Array.isArray(data) ? data : [];

    moodSwitcher
      .querySelectorAll(".mood-btn")
      .forEach((button) => button.remove());

    moods.forEach((mood) => {
      if (!mood || !mood.key) {
        return;
      }

      const button = document.createElement("button");

      button.type = "button";
      button.className =
        "mood-btn" + (mood.key === currentMood ? " active" : "");
      button.textContent = moodLabelShort(mood.key);
      button.dataset.mood = mood.key;

      button.addEventListener("click", () => {
        selectMood(mood.key);
      });

      moodSwitcher.appendChild(button);
    });
  } catch (error) {
    console.error("Ошибка загрузки настроений:", error);

    moodSwitcher.innerHTML =
      '<span class="loading">Не удалось загрузить настроения.</span>';
  }
}

function selectMood(key) {
  currentMood = key;

  moodSwitcher.querySelectorAll(".mood-btn").forEach((button) => {
    button.classList.toggle("active", button.dataset.mood === key);
  });

  if (modalOverlay.classList.contains("open") && currentNewsId) {
    loadRewrite(currentNewsId);
  }
}

async function loadNews() {
  try {
    const response = await fetch(`${API}/news`);
    const data = await readJsonResponse(response);

    if (!response.ok) {
      throw new Error(getErrorMessage(data, "Не удалось загрузить новости."));
    }

    const items = Array.isArray(data) ? data : [];

    grid.innerHTML = "";

    if (!items.length) {
      grid.innerHTML =
        "<p class='loading'>Новостей нет. Запустите backend/fetch_news.py</p>";
      return;
    }

    items.forEach((item) => {
      const card = document.createElement("div");

      card.className = "card";
      card.innerHTML = `
        <span class="card-source">${escapeHtml(item.source_name)}</span>
        <p class="card-title">${escapeHtml(item.title)}</p>
        <span class="card-date">${escapeHtml(
          formatDate(item.published_at)
        )}</span>
      `;

      card.addEventListener("click", () => {
        openModal(item.id);
      });

      grid.appendChild(card);
    });
  } catch (error) {
    console.error("Ошибка загрузки новостей:", error);

    grid.innerHTML =
      "<p class='loading'>Не удалось загрузить новости.</p>";
  }
}

async function openModal(newsId) {
  currentNewsId = newsId;

  try {
    const response = await fetch(`${API}/news/${newsId}`);
    const news = await readJsonResponse(response);

    if (!response.ok) {
      throw new Error(getErrorMessage(news, "Новость не найдена."));
    }

    modalTitle.textContent = news.title || "Без заголовка";
    modalSource.textContent = news.source_name || "";
    modalLink.href = news.source_url || "#";
    modalDate.textContent = formatDate(news.published_at);
    modalOriginal.textContent = news.original_text || "";

    modalOverlay.classList.add("open");

    await loadRewrite(newsId);
  } catch (error) {
    console.error("Ошибка открытия новости:", error);
    modalOverlay.classList.remove("open");
  }
}

async function loadRewrite(newsId) {
  const moodMeta = moods.find((mood) => mood.key === currentMood);

  // Важно: передаём строковый ключ, а не объект moodMeta.
  modalMoodName.textContent = moodMeta
    ? moodLabelShort(moodMeta.key)
    : moodLabelShort(currentMood);

  modalRewritten.textContent = "";
  modalFactsWarning.className = "hidden";
  modalFactsWarning.textContent = "";
  modalRewriteStatus.textContent = "Переписываю…";

  try {
    const response = await fetch(
      `${API}/news/${newsId}/rewrite?mood=${encodeURIComponent(currentMood)}`
    );

    const data = await readJsonResponse(response);

    if (!response.ok) {
      modalRewriteStatus.textContent = "";
      modalRewritten.textContent = getErrorMessage(
        data,
        "AI не настроен. Добавьте AI_API_KEY в .env."
      );
      return;
    }

    if (!data || typeof data !== "object") {
      throw new Error("Сервер вернул некорректный ответ.");
    }

    modalRewriteStatus.textContent = data.cached
      ? "Взято из кэша"
      : "Только что сгенерировано";

    // Берём именно текстовое поле, а не весь объект ответа.
    modalRewritten.textContent =
      typeof data.rewritten_text === "string"
        ? data.rewritten_text
        : "Рерайт не получен.";

    const factsOk =
      data.facts_ok === true ||
      data.facts_ok === 1 ||
      data.facts_ok === "true";

    const missingFacts = Array.isArray(data.missing_facts)
      ? data.missing_facts
      : [];

    if (factsOk) {
      modalFactsWarning.className = "facts-ok";
      modalFactsWarning.textContent =
        "✓ Автопроверка: числа, цитаты и имена из оригинала на месте.";
    } else {
      modalFactsWarning.className = "facts-warning";

      const details = missingFacts.length
        ? ` ${missingFacts.join("; ")}`
        : "";

      modalFactsWarning.textContent =
        "⚠ Автопроверка нашла возможные расхождения с оригиналом." + details;
    }

    modalFactsWarning.classList.remove("hidden");
  } catch (error) {
    console.error("Ошибка рерайта:", error);

    modalRewriteStatus.textContent = "";
    modalRewritten.textContent =
      "Ошибка запроса к серверу. Проверьте окно Uvicorn.";
  }
}

function closeModal() {
  modalOverlay.classList.remove("open");
  currentNewsId = null;
}

modalClose.addEventListener("click", closeModal);

modalOverlay.addEventListener("click", (event) => {
  if (event.target === modalOverlay) {
    closeModal();
  }
});

(async function init() {
  await loadMoods();
  await loadNews();

  // Поддержка ссылки вида:
  // http://127.0.0.1:8000/#open=44&mood=ironic
  const openMatch = window.location.hash.match(/open=(\d+)/);

  if (openMatch) {
    const moodMatch = window.location.hash.match(/mood=([\w-]+)/);

    if (
      moodMatch &&
      moods.some((mood) => mood.key === moodMatch[1])
    ) {
      selectMood(moodMatch[1]);
    }

    await openModal(Number(openMatch[1]));
  }
})();
