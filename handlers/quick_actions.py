# handlers/quick_actions.py
"""
Хэндлер для кнопки ⚡ Быстрые действия.
Цепочка:
  1. Пользователь нажимает кнопку → бот просит описать задачу
  2. Пользователь пишет запрос → LLM разбирает намерение
  3. Executor выполняет цепочку API-вызовов
  4. Бот отправляет итоговый ответ
"""
from maxapi import Router, F
from maxapi.types import MessageCreated
from maxapi.context import MemoryContext, StatesGroup, State

from services.gemini_llm_service import parse_user_intent
from services.quick_actions_executor import execute_plan
from logs.log_collector import get_logger

quick_actions_router = Router()
logger = get_logger("quick_actions")


class QuickActionsState(StatesGroup):
    waiting_for_query = State()


# ── Точка входа: кнопка "⚡ Быстрые действия" ────────────────────────────────

@quick_actions_router.message_created(
    F.message.body.text == "⚡ Быстрые действия"
)
async def quick_actions_entry(event: MessageCreated, context: MemoryContext) -> None:
    await context.set_state(QuickActionsState.waiting_for_query)
    await event.message.answer(
        "⚡ *Быстрые действия*\n\nОпишите, что нужно сделать или изменить...\n\n"
        "_Примеры:_\n"
        "• Поменяй исполнителя в заявке 254 на Терехина\n"
        "• Покажи список аварий\n"
        "• Найди обращения от номера 79001234567\n"
        "• Покажи список домов\n\n"
        "Или напишите «Главное меню» для выхода."
    )


# ── Обработка текстового запроса пользователя ─────────────────────────────────

@quick_actions_router.message_created(
    QuickActionsState.waiting_for_query,
    F.message.body.text
)
async def quick_actions_process(event: MessageCreated, context: MemoryContext) -> None:
    user_text = event.message.body.text.strip()

    # Выход по ключевому слову
    if user_text.lower() in ("главное меню", "/main", "меню"):
        await context.set_state(None)
        await event.message.answer("Возврат в главное меню.")
        return

    state_data = await context.get_data()
    org_id: int = state_data.get("choosen_org_id")
    user_role: str = state_data.get("user_role", "manager")

    if not org_id:
        await event.message.answer("❌ Организация не выбрана. Вернитесь в главное меню и выберите организацию.")
        await context.set_state(None)
        return

    # Промежуточный прогресс-сообщения через замыкание
    async def progress(text: str) -> None:
        try:
            await event.message.answer(text)
        except Exception as e:
            logger.warning("Не удалось отправить прогресс-сообщение: %s", e)

    # ── Шаг 1: LLM разбирает запрос ──────────────────────────────────────────
    await progress("🤖 Анализирую запрос...")
    try:
        plan = await parse_user_intent(user_text, org_id)
    except Exception as e:
        logger.error("Ошибка LLM: %s", e)
        await event.message.answer("❌ Ошибка при обработке запроса. Попробуйте ещё раз.")
        return

    summary = plan.get("summary", "")
    if summary:
        await progress(f"📌 {summary}")

    # ── Шаг 2: Executor выполняет план ───────────────────────────────────────
    try:
        result_text = await execute_plan(plan, org_id, user_role, progress)
    except Exception as e:
        logger.error("Ошибка executor: %s", e)
        result_text = "❌ Произошла ошибка при выполнении действия. Попробуйте позже."

    await event.message.answer(result_text)

    # После ответа остаёмся в состоянии, чтобы можно было задать следующий вопрос
    await event.message.answer(
        "💬 Можете задать следующий вопрос или написите «Главное меню» для выхода."
    )