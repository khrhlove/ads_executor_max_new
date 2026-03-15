# keyboards/quick_actions_kb.py
from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types.attachments.buttons import CallbackButton, MessageButton


def quick_actions_menu():
    """Главное меню раздела ⚡ Быстрые действия."""
    builder = InlineKeyboardBuilder()
    builder.row(
        CallbackButton(text="📊 Сводка дня", payload="qa_summary"),
        CallbackButton(text="🔍 Найти обращение", payload="qa_search_appeal"),
    )
    builder.row(
        CallbackButton(text="🚨 Активные аварии", payload="qa_emergencies"),
        CallbackButton(text="🏠 Список домов", payload="qa_houses"),
    )
    builder.row(
        CallbackButton(text="📍 Участки", payload="qa_sectors"),
        CallbackButton(text="🤖 Спросить ИИ", payload="qa_ask_llm"),
    )
    builder.row(CallbackButton(text="◀️ Главное меню", payload="main"))
    return builder.as_markup()


def quick_actions_button():
    """Кнопка для главного меню бота."""
    builder = InlineKeyboardBuilder()
    builder.row(MessageButton(text="⚡ Быстрые действия"))
    return builder.as_markup()


def llm_chat_keyboard():
    """Клавиатура во время LLM-диалога."""
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text="🧹 Очистить историю", payload="qa_llm_clear"))
    builder.row(CallbackButton(text="◀️ Назад", payload="qa_back"))
    return builder.as_markup()


def appeal_search_result_kb(appeal_id: int, org_serial: str):
    builder = InlineKeyboardBuilder()
    builder.row(
        CallbackButton(
            text=f"✏️ Открыть #{org_serial}",
            payload=f"qa_appeal_open_{appeal_id}"
        )
    )
    builder.row(CallbackButton(text="🔍 Новый поиск", payload="qa_search_appeal"))
    builder.row(CallbackButton(text="◀️ Назад", payload="qa_back"))
    return builder.as_markup()


def back_to_quick_actions():
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text="◀️ Назад к быстрым действиям", payload="qa_back"))
    return builder.as_markup()