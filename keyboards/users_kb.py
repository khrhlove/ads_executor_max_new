# ==== keyboards/users_kb.py ====
from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types.attachments.buttons import CallbackButton, MessageButton
from services.users_service import USER_STATUSES, CHANGEABLE_STATUSES


def format_user_label(user: dict) -> str:
    """Короткая строка для кнопки: ФИО + статус."""
    full_name = user.get("fullName") or "Без имени"
    status_id = user.get("status")
    status_label = USER_STATUSES.get(status_id, f"[{status_id}]")
    # Обрезаем до 41 символа (лимит MAX)
    label = f"{full_name} | {status_label}"
    return label[:41]


def users_search_results_kb(users: list[dict]) -> object:
    """Список найденных пользователей — кнопка на каждого."""
    builder = InlineKeyboardBuilder()
    for user in users[:15]:  # не больше 15 результатов
        builder.row(
            CallbackButton(
                text=format_user_label(user),
                payload=f"usr_select_{user['id']}"
            )
        )
    builder.row(CallbackButton(text="❌ Отмена", payload="usr_cancel"))
    return builder.as_markup()


def user_status_change_kb(user_id: int, current_status: int) -> object:
    """Клавиатура смены статуса конкретного пользователя."""
    builder = InlineKeyboardBuilder()
    for status_id, label in CHANGEABLE_STATUSES.items():
        if status_id == current_status:
            # Подсвечиваем текущий статус
            builder.row(
                CallbackButton(
                    text=f"▶ {label} (текущий)",
                    payload=f"usr_status_{user_id}_{status_id}"
                )
            )
        else:
            builder.row(
                CallbackButton(
                    text=label,
                    payload=f"usr_status_{user_id}_{status_id}"
                )
            )
    builder.row(CallbackButton(text="🔙 Назад к поиску", payload="usr_back_search"))
    builder.row(CallbackButton(text="❌ Отмена", payload="usr_cancel"))
    return builder.as_markup()


def user_status_confirm_kb(user_id: int, new_status: int) -> object:
    """Подтверждение смены статуса."""
    builder = InlineKeyboardBuilder()
    builder.row(
        CallbackButton(text="✅ Подтвердить", payload=f"usr_confirm_{user_id}_{new_status}"),
        CallbackButton(text="❌ Отмена", payload=f"usr_select_{user_id}"),
    )
    return builder.as_markup()


def users_main_kb() -> object:
    """Кнопка входа в поиск пользователей (для admin_kb)."""
    builder = InlineKeyboardBuilder()
    builder.row(MessageButton(text="👤 Поиск пользователей"))
    return builder.as_markup()