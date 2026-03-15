# services/gemini_llm_service.py
"""
LLM-роутер через Google GenAI с авто-фоллбэком.
- Таймаут 120 сек на модель
- ResourceExhausted (429) → rate limit, пауза + retry той же модели 1 раз
- ClientError 404/403 → модель недоступна, пропускаем
- Все остальные ошибки → пропускаем
"""
import asyncio
import json
import logging
from typing import Optional

from google import genai
from google.genai import types
from google.genai import errors as genai_errors

from conf.configure import google_api_key

logger = logging.getLogger("llm_service")

MODEL_TIMEOUT = 120.0       # секунд до таймаута
RATE_LIMIT_PAUSE = 15.0     # пауза после 429 (free tier retry delay ~5-12 сек)
RATE_LIMIT_RETRIES = 1      # сколько раз повторить модель после rate limit

MODELS_BY_PRIORITY = [
    "gemini-2.5-flash",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    # Добавьте сюда платные модели если появятся:
    # "gemini-1.5-pro",
]

SYSTEM_PROMPT = """Ты — ИИ-диспетчер CRM-системы АДС365.
Твоя задача: разобрать запрос пользователя и вернуть ТОЛЬКО валидный JSON с планом действий.
Никакого текста вне JSON! Никаких комментариев внутри JSON!

КРИТИЧЕСКИ ВАЖНО:
- appeal_id — внутренний технический id, пользователи его НЕ знают. Поле appeal_id ВСЕГДА null.
- Число из запроса типа "заявка 4912" или "обращение 254" — это ВСЕГДА org_serial, не appeal_id.
- org_serial — номер обращения в организации, который видит пользователь.
- Для всех операций с обращениями используй ТОЛЬКО org_serial.
- user_id в params — тоже всегда null, используй только user_surname для поиска по фамилии.

Доступные действия (action):
- get_appeal              — найти обращение (нужно: org_serial или resident_phone)
- get_appeal_executors    — список доступных исполнителей для обращения (нужно: org_serial)
- change_appeal           — изменить поле обращения (нужно: org_serial + changes)
- get_appeals_list        — список обращений с фильтрами
- get_emergencies         — список активных аварий
- create_emergency        — создать аварию (нужно: address_hint или house_id, description)
- get_houses              — список домов организации
- get_house               — информация о конкретном доме (нужно: address_hint или house_id)
- get_sectors             — список участков организации
- get_users               — список пользователей (можно: user_surname, role)
- get_user                — информация о конкретном пользователе (нужно: user_surname или user_id)
- change_user             — изменить пользователя (нужно: user_surname + changes)
- not_supported           — действие невозможно через бота (создание дома, сложные настройки и т.п.)
- unknown                 — запрос непонятен, нужно уточнение

Схема ответа (строго соблюдай, без комментариев и лишних полей):
{
  "action": "<одно из действий выше>",
  "params": {
    "org_serial": <int или null>,
    "resident_phone": "<строка или null>",
    "appeal_id": null,
    "house_id": <int или null>,
    "address_hint": "<строка или null>",
    "user_surname": "<строка или null>",
    "user_id": null,
    "role": "<строка или null>",
    "status": [],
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
  "clarification_needed": "<строка с вопросом или null>",
  "summary": "<одна строка — что будет сделано>"
}

Маппинг статусов обращений (используй числа в changes.status):
1 = Новое, 2 = В работе, 3 = Завершено, 4 = Отменено, 5 = Не назначено

Маппинг приоритетов (используй числа в changes.priority):
1 = Критический, 2 = Высокий, 3 = Средний, 4 = Низкий

Примеры:

Запрос: "Поменяй исполнителя в заявке 254 на Терехина"
{"action":"change_appeal","params":{"org_serial":254,"appeal_id":null,"user_surname":"Терехин","resident_phone":null,"house_id":null,"address_hint":null,"user_id":null,"role":null,"status":[],"changes":{"user_execute":null,"status":null,"master":null,"description":null,"priority":null,"planned_visit_date":null,"planned_visit_from_time":null,"planned_visit_to_time":null}},"clarification_needed":null,"summary":"Изменить исполнителя в обращении №254 на Терехина"}

Запрос: "Покажи список аварий"
{"action":"get_emergencies","params":{"org_serial":null,"appeal_id":null,"resident_phone":null,"house_id":null,"address_hint":null,"user_surname":null,"user_id":null,"role":null,"status":[],"changes":{"user_execute":null,"status":null,"master":null,"description":null,"priority":null,"planned_visit_date":null,"planned_visit_from_time":null,"planned_visit_to_time":null}},"clarification_needed":null,"summary":"Показать активные аварии"}

Запрос: "Кого можно назначить исполнителем в заявке 4896"
{"action":"get_appeal_executors","params":{"org_serial":4896,"appeal_id":null,"resident_phone":null,"house_id":null,"address_hint":null,"user_surname":null,"user_id":null,"role":null,"status":[],"changes":{"user_execute":null,"status":null,"master":null,"description":null,"priority":null,"planned_visit_date":null,"planned_visit_from_time":null,"planned_visit_to_time":null}},"clarification_needed":null,"summary":"Показать доступных исполнителей для обращения №4896"}

Запрос: "Измени статус заявки 100 на Завершена"
{"action":"change_appeal","params":{"org_serial":100,"appeal_id":null,"resident_phone":null,"house_id":null,"address_hint":null,"user_surname":null,"user_id":null,"role":null,"status":[],"changes":{"user_execute":null,"status":3,"master":null,"description":null,"priority":null,"planned_visit_date":null,"planned_visit_from_time":null,"planned_visit_to_time":null}},"clarification_needed":null,"summary":"Изменить статус обращения №100 на Завершено"}

Запрос: "Добавь новый дом ул. Ленина 5"
{"action":"not_supported","params":{"org_serial":null,"appeal_id":null,"resident_phone":null,"house_id":null,"address_hint":"ул. Ленина 5","user_surname":null,"user_id":null,"role":null,"status":[],"changes":{"user_execute":null,"status":null,"master":null,"description":null,"priority":null,"planned_visit_date":null,"planned_visit_from_time":null,"planned_visit_to_time":null}},"clarification_needed":null,"summary":"Создание домов доступно только через веб-интерфейс АДС365"}

Запрос: "Найди обращения от номера 79994608893"
{"action":"get_appeal","params":{"org_serial":null,"appeal_id":null,"resident_phone":"79994608893","house_id":null,"address_hint":null,"user_surname":null,"user_id":null,"role":null,"status":[],"changes":{"user_execute":null,"status":null,"master":null,"description":null,"priority":null,"planned_visit_date":null,"planned_visit_from_time":null,"planned_visit_to_time":null}},"clarification_needed":null,"summary":"Найти обращения по телефону 79994608893"}
"""

# Инициализируем клиент один раз
_client: Optional[genai.Client] = None


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=google_api_key)
    return _client


def _strip_markdown(content: str) -> str:
    """Убирает ```json ... ``` обёртки, если модель их добавила."""
    if "```" not in content:
        return content
    for part in content.split("```"):
        part = part.strip()
        if part.startswith("json"):
            part = part[4:].strip()
        if part.startswith("{"):
            return part
    return content


async def _call_model(model: str, user_message: str, org_id: int) -> tuple[Optional[dict], str]:
    """
    Вызов одной модели Google GenAI.
    Возвращает (результат, статус).
    Статусы: ok | rate_limit | not_found | error | timeout
    """
    client = _get_client()

    contents = [
        types.Content(
            role="user",
            parts=[
                types.Part(text=f"org_id пользователя: {org_id}\nЗапрос: {user_message}")
            ],
        )
    ]
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        max_output_tokens=1024,   # увеличено: 512 не хватало — JSON обрезался
        temperature=0.1,
        response_mime_type="application/json",
    )

    try:
        response = await asyncio.wait_for(
            asyncio.to_thread(
                client.models.generate_content,
                model=model,
                contents=contents,
                config=config,
            ),
            timeout=MODEL_TIMEOUT,
        )
    except asyncio.TimeoutError:
        logger.warning("[%s] таймаут %.0f сек", model, MODEL_TIMEOUT)
        return None, "timeout"
    except genai_errors.ClientError as e:
        code = getattr(e, "status_code", None) or getattr(e, "code", None)
        msg = str(e)
        if code == 429 or "429" in msg or "quota" in msg.lower() or "resource_exhausted" in msg.lower():
            logger.warning("[%s] rate limit (429): %s", model, e)
            return None, "rate_limit"
        if code in (404, 403) or "not found" in msg.lower() or "permission" in msg.lower():
            logger.warning("[%s] модель недоступна (%s): %s", model, code, e)
            return None, "not_found"
        logger.warning("[%s] client error (%s): %s", model, code, e)
        return None, "error"
    except genai_errors.ServerError as e:
        logger.warning("[%s] server error: %s", model, e)
        return None, "error"
    except Exception as e:
        logger.warning("[%s] неожиданная ошибка: %s", model, e)
        return None, "error"

    # Извлекаем текст ответа
    try:
        content = response.text.strip()
    except (AttributeError, ValueError) as e:
        finish = getattr(response.candidates[0], "finish_reason", "unknown") if response.candidates else "unknown"
        logger.warning("[%s] нет текста в ответе (finish_reason=%s): %s", model, finish, e)
        return None, "error"

    content = _strip_markdown(content)

    try:
        result = json.loads(content)
        if not isinstance(result, dict) or "action" not in result:
            logger.warning("[%s] некорректная схема: %s", model, content[:200])
            return None, "error"
        return result, "ok"
    except json.JSONDecodeError as e:
        logger.warning("[%s] JSON error: %s | content: %s", model, e, content[:300])
        return None, "error"


async def parse_user_intent(user_message: str, org_id: int) -> dict:
    """
    Перебирает модели по приоритету с умной обработкой ошибок.
    При rate limit — делает паузу и повторяет ту же модель 1 раз.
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
            # Пробуем подождать и повторить ту же модель 1 раз
            logger.info("[%s] пауза %.0f сек перед retry...", model, RATE_LIMIT_PAUSE)
            await asyncio.sleep(RATE_LIMIT_PAUSE)
            result, status = await _call_model(model, user_message, org_id)
            if status == "ok":
                logger.info("Retry успех: модель=%s action=%s", model, result.get("action"))
                return result
            # Retry тоже не помог — переходим к следующей модели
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