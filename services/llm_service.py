# services/llm_service.py
"""
LLM-роутер через OpenRouter с авто-фоллбэком.
- Таймаут 10 сек на модель
- 404 → модель недоступна, пропускаем
- 429 → rate limit, пауза 2 сек перед следующей
- 400 → плохой запрос к модели, пропускаем
- Все остальные ошибки → пропускаем
"""
import asyncio
import json
import logging
from typing import Optional

from conf.connect import ext_client
from conf.configure import openrouter_api_key

logger = logging.getLogger("llm_service")

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL_TIMEOUT = 120.0       # секунд до таймаута
RATE_LIMIT_PAUSE = 2.0     # пауза после 429

MODELS_BY_PRIORITY = [
    "z-ai/glm-4.5-air:free",
    "deepseek/deepseek-r1-0528:free",
    "tngtech/deepseek-r1t2-chimera:free",
    "tngtech/deepseek-r1t-chimera:free",
    # "qwen/qwen3-next-80b-a3b-instruct:free",
    # "qwen/qwen3-coder:free",
    # "qwen/qwen3-4b:free",
    # "qwen/qwen-2.5-vl-7b-instruct:free",
    # "google/gemma-3-27b-it:free",
    # "google/gemma-3-12b-it:free",
    # "google/gemma-3-4b-it:free",
    # "google/gemma-3n-e4b-it:free",
    # "google/gemma-3n-e2b-it:free",
    # "mistralai/mistral-small-3.1-24b-instruct:free",
    # "meta-llama/llama-3.3-70b-instruct:free",
    # "meta-llama/llama-3.2-3b-instruct:free",
    # "meta-llama/llama-3.1-405b-instruct:free",
    # "nousresearch/hermes-3-llama-3.1-405b:free",
]

SYSTEM_PROMPT = """Ты — ИИ-диспетчер CRM-системы АДС365.
Твоя задача: разобрать запрос пользователя и вернуть ТОЛЬКО валидный JSON с планом действий.
Никакого текста вне JSON!

Доступные действия (action):
- get_appeal          — найти обращение (нужно: org_serial или resident_phone)
- change_appeal       — изменить поле обращения (нужно: appeal_id + поля)
- get_appeals_list    — список обращений (нужно: filters)
- get_emergencies     — список аварий
- create_emergency    — создать аварию (нужно: house_id, description)
- get_houses          — список домов организации
- get_house           — информация о доме (нужно: house_id или address)
- get_sectors         — список участков
- get_users           — список пользователей (можно: surname, role)
- get_user            — информация о пользователе (нужно: user_id или surname)
- change_user         — изменить пользователя (нужно: user_id + поля)
- unknown             — запрос непонятен, нужно уточнение

Схема ответа:
{
  "action": "<одно из действий выше>",
  "params": {
    "org_serial": <int или null>,
    "resident_phone": "<строка или null>",
    "appeal_id": <int или null>,
    "house_id": <int или null>,
    "address_hint": "<строка или null>",
    "user_surname": "<строка или null>",
    "user_id": <int или null>,
    "role": "<строка или null>",
    "status": [<int>],
    "changes": {
      "user_execute": <int или null>,
      "status": <int или null>,
      "master": <int или null>,
      "description": "<строка или null>",
      "priority": <int или null>,
      "planned_visit_date": "<YYYY-MM-DD или null>",
      "planned_visit_from_time": "<HH:MM или null>",
      "planned_visit_to_time": "<HH:MM или null>"
    }
  },
  "clarification_needed": "<строка с вопросом, если action=unknown, иначе null>",
  "summary": "<одна строка — что будет сделано>"
}

Примеры:
Запрос: "Поменяй исполнителя в заявке 254 на Терехина"
{"action":"change_appeal","params":{"org_serial":254,"changes":{"user_execute":null},"user_surname":"Терехин"},"clarification_needed":null,"summary":"Изменить исполнителя в обращении №254 на Терехина"}

Запрос: "Покажи список аварий"
{"action":"get_emergencies","params":{},"clarification_needed":null,"summary":"Показать активные аварии"}

Запрос: "Найди обращения от номера 79994608893"
{"action":"get_appeal","params":{"resident_phone":"79994608893","org_serial":null},"clarification_needed":null,"summary":"Найти обращения по телефону 79994608893"}
"""


async def _call_model(model: str, user_message: str, org_id: int) -> tuple[Optional[dict], str]:
    """
    Вызов одной модели.
    Возвращает (результат, статус).
    Статусы: ok | rate_limit | not_found | error | timeout
    """
    client = await ext_client()
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"org_id пользователя: {org_id}\nЗапрос: {user_message}",
            },
        ],
        "max_tokens": 512,
        "temperature": 0.1,
    }
    headers = {
        "Authorization": f"Bearer {openrouter_api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://ads365bot",
        "X-Title": "ADS365 Bot",
    }

    try:
        resp = await asyncio.wait_for(
            client.post(OPENROUTER_URL, json=payload, headers=headers),
            timeout=MODEL_TIMEOUT,
        )
    except asyncio.TimeoutError:
        logger.warning("[%s] таймаут %.0f сек", model, MODEL_TIMEOUT)
        return None, "timeout"
    except Exception as e:
        logger.warning("[%s] сетевая ошибка: %s", model, e)
        return None, "error"

    status_code = resp.status_code

    if status_code == 429:
        logger.warning("[%s] rate limit (429), пауза %.1f сек", model, RATE_LIMIT_PAUSE)
        return None, "rate_limit"

    if status_code == 404:
        logger.warning("[%s] модель не найдена (404)", model)
        return None, "not_found"

    if status_code == 400:
        logger.warning("[%s] bad request (400)", model)
        return None, "error"

    if status_code != 200:
        logger.warning("[%s] неожиданный статус %d", model, status_code)
        return None, "error"

    # Парсим ответ
    try:
        data = resp.json()
        content = data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, Exception) as e:
        logger.warning("[%s] не удалось прочитать ответ: %s", model, e)
        return None, "error"

    # Убираем markdown-обёртки если модель добавила ```json ... ```
    if "```" in content:
        parts = content.split("```")
        for part in parts:
            part = part.strip()
            if part.startswith("json"):
                part = part[4:].strip()
            if part.startswith("{"):
                content = part
                break

    try:
        result = json.loads(content)
        if not isinstance(result, dict) or "action" not in result:
            logger.warning("[%s] некорректная схема: %s", model, content[:200])
            return None, "error"
        return result, "ok"
    except json.JSONDecodeError as e:
        logger.warning("[%s] JSON error: %s | content: %s", model, e, content[:200])
        return None, "error"


async def parse_user_intent(user_message: str, org_id: int) -> dict:
    """
    Перебирает модели по приоритету с умной обработкой ошибок.
    При полном отказе возвращает action=unknown.
    """
    for model in MODELS_BY_PRIORITY:
        logger.info("Пробуем модель: %s", model)
        result, status = await _call_model(model, user_message, org_id)

        if status == "ok":
            logger.info("Успех: модель=%s action=%s", model, result.get("action"))
            return result

        if status == "not_found":
            continue  # модель недоступна на аккаунте

        if status == "rate_limit":
            await asyncio.sleep(RATE_LIMIT_PAUSE)
            continue

        # timeout / error — сразу следующая
        continue

    logger.error("Все модели недоступны. Запрос: %s", user_message)
    return {
        "action": "unknown",
        "params": {},
        "clarification_needed": (
            "Сервис анализа запросов временно недоступен. "
            "Попробуйте позже или обратитесь через стандартные разделы меню."
        ),
        "summary": "",
    }