# ==== handlers/users_panel.py ====
"""
Quick-action: Поиск пользователей и смена их статуса.

FSM-поток:
  UserSearch.waiting_query  → пользователь вводит поисковый запрос
  UserSearch.choosing_user  → пользователь выбирает из списка
  UserSearch.choosing_status → пользователь выбирает новый статус
  UserSearch.confirm_status  → пользователь подтверждает смену

Handler → Service (services/users_service.py) → HTTP Client (conf/connect.py)
"""

from create_bot import bot, admins
from maxapi import Router, F
from maxapi.types import MessageCreated, MessageCallback
from maxapi.context import MemoryContext, StatesGroup, State
from filters.is_admin import IsAdmin
from keyboards.admin_kb import main_admin
from keyboards.users_kb import (
    users_search_results_kb,
    user_status_change_kb,
    user_status_confirm_kb,
)
from services.users_service import (
    search_users,
    get_user_by_id,
    update_user_status,
    USER_STATUSES,
    CHANGEABLE_STATUSES,
)
from logs.log_collector import get_logger

logger = get_logger("users_panel")

users_router = Router()

# ---------------------------------------------------------------------------
# FSM States
# ---------------------------------------------------------------------------

class UserSearch(StatesGroup):
    waiting_query   = State()
    choosing_user   = State()
    choosing_status = State()
    confirm_status  = State()
# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _format_user_card(user: dict) -> str:
    """Карточка пользователя для отображения в чате."""
    status_id  = user.get("status")
    status_lbl = USER_STATUSES.get(status_id, f"[{status_id}]")
    role_obj   = user.get("role") or {}
    role_name  = next(iter(role_obj.values()), "—") if role_obj else "—"
    lines = [
        f"👤 <b>{user.get('fullName', '—')}</b>",
        f"🆔 ID: {user.get('id')}",
        f"📧 Email: {user.get('email') or '—'}",
        f"📞 Телефон: {user.get('phone') or '—'}",
        f"💼 Роль: {role_name}",
        f"📌 Статус: {status_lbl}",
    ]
    return "\n".join(lines)

# ---------------------------------------------------------------------------
# Entry point — кнопка «👤 Поиск пользователей» в admin_kb
# ---------------------------------------------------------------------------

@users_router.message_created(
    F.message.body.text == "👤 Поиск пользователей",
    IsAdmin(),
)
async def users_search_entry(event: MessageCreated, context: MemoryContext):
    """Точка входа в quick-action поиска пользователей."""
    await bot.send_action(event.message.sender.user_id)
    await context.set_state(UserSearch.waiting_query)
    await event.message.answer(
        "🔍 <b>Поиск пользователей</b>\n\n"
        "Введите ФИО, фамилию, email или телефон пользователя:",
        parse_mode="html",
    )
    logger.info(f"Admin {event.message.sender.user_id} entered user search")

# ---------------------------------------------------------------------------
# Ввод поискового запроса
# ---------------------------------------------------------------------------

@users_router.message_created(
    F.message.body.text,
    UserSearch.waiting_query,
)
async def users_search_query(event: MessageCreated, context: MemoryContext):
    query = event.message.body.text.strip()
    user_id = event.message.sender.user_id
    await bot.send_action(user_id)

    users = await search_users(query)

    if not users:
        await event.message.answer(
            f"😔 По запросу <b>{query}</b> ничего не найдено.\n\n"
            "Попробуйте другой запрос или нажмите /admin для выхода.",
            parse_mode="html",
        )
        return

    await context.update_data(last_query=query)
    await context.set_state(UserSearch.choosing_user)

    await event.message.answer(
        f"🔍 Найдено: <b>{len(users)}</b> пользователей. Выберите нужного:",
        attachments=[users_search_results_kb(users)],
        parse_mode="html",
    )
    logger.info(f"Admin {user_id} searched '{query}', found {len(users)}")

# ---------------------------------------------------------------------------
# Выбор пользователя из списка
# ---------------------------------------------------------------------------

@users_router.message_callback(
    F.callback.payload.startswith("usr_select_"),
    UserSearch.choosing_user,
)
async def users_select_user(event: MessageCallback, context: MemoryContext):
    raw_id = event.callback.payload.removeprefix("usr_select_")
    admin_id = event.callback.user.user_id
    await bot.send_action(admin_id)

    try:
        target_id = int(raw_id)
    except ValueError:
        await event.message.answer("⚠️ Некорректный идентификатор пользователя.")
        return

    user = await get_user_by_id(target_id)
    if not user:
        await event.message.answer("⚠️ Пользователь не найден. Попробуйте снова.")
        return

    await context.update_data(selected_user_id=target_id)
    await context.set_state(UserSearch.choosing_status)

    card = _format_user_card(user)
    current_status = user.get("status")

    await bot.edit_message(
        message_id=event.message.body.mid,
        text=f"{card}\n\n<b>Выберите новый статус:</b>",
        attachments=[user_status_change_kb(target_id, current_status)],
        parse_mode="html",
    )
    logger.info(f"Admin {admin_id} selected user {target_id}")

# ---------------------------------------------------------------------------
# Выбор нового статуса
# ---------------------------------------------------------------------------

@users_router.message_callback(
    F.callback.payload.startswith("usr_status_"),
    UserSearch.choosing_status,
)
async def users_pick_status(event: MessageCallback, context: MemoryContext):
    # payload: usr_status_{user_id}_{status_id}
    parts = event.callback.payload.split("_")
    # parts = ['usr', 'status', user_id, status_id]
    if len(parts) < 4:
        await event.message.answer("⚠️ Ошибка в формате запроса.")
        return

    try:
        target_id  = int(parts[2])
        new_status = int(parts[3])
    except ValueError:
        await event.message.answer("⚠️ Некорректные данные.")
        return

    if new_status not in CHANGEABLE_STATUSES:
        await event.message.answer("⚠️ Недопустимый статус.")
        return

    await context.update_data(pending_status=new_status)
    await context.set_state(UserSearch.confirm_status)

    new_label = CHANGEABLE_STATUSES[new_status]
    user = await get_user_by_id(target_id)
    user_name = user.get("fullName", f"ID {target_id}") if user else f"ID {target_id}"

    await bot.edit_message(
        message_id=event.message.body.mid,
        text=(
            f"⚠️ <b>Подтвердите смену статуса</b>\n\n"
            f"👤 Пользователь: <b>{user_name}</b>\n"
            f"📌 Новый статус: <b>{new_label}</b>"
        ),
        attachments=[user_status_confirm_kb(target_id, new_status)],
        parse_mode="html",
    )
    logger.info(
        f"Admin {event.callback.user.user_id} picked status {new_status} for user {target_id}"
    )

# ---------------------------------------------------------------------------
# Подтверждение смены статуса
# ---------------------------------------------------------------------------

@users_router.message_callback(
    F.callback.payload.startswith("usr_confirm_"),
    UserSearch.confirm_status,
)
async def users_confirm_status(event: MessageCallback, context: MemoryContext):
    # payload: usr_confirm_{user_id}_{status_id}
    parts = event.callback.payload.split("_")
    admin_id = event.callback.user.user_id

    try:
        target_id  = int(parts[2])
        new_status = int(parts[3])
    except (ValueError, IndexError):
        await event.message.answer("⚠️ Ошибка в формате запроса.")
        return

    await bot.send_action(admin_id)
    success = await update_user_status(target_id, new_status)

    new_label = CHANGEABLE_STATUSES.get(new_status, str(new_status))

    if success:
        await bot.edit_message(
            message_id=event.message.body.mid,
            text=(
                f"✅ Статус пользователя <b>ID {target_id}</b> успешно изменён на "
                f"<b>{new_label}</b>"
            ),
            parse_mode="html",
        )
        logger.info(
            f"Admin {admin_id} changed status of user {target_id} → {new_status}"
        )
    else:
        await bot.edit_message(
            message_id=event.message.body.mid,
            text="❌ Не удалось изменить статус. Попробуйте позже или обратитесь в поддержку.",
            parse_mode="html",
        )
        logger.error(
            f"Admin {admin_id} FAILED to change status of user {target_id} → {new_status}"
        )

    await context.set_state(None)
    await event.message.answer("Что дальше?", attachments=[main_admin()])

# ---------------------------------------------------------------------------
# «Назад к поиску» — возврат к вводу запроса
# ---------------------------------------------------------------------------

@users_router.message_callback(
    F.callback.payload == "usr_back_search",
)
async def users_back_to_search(event: MessageCallback, context: MemoryContext):
    await bot.edit_message(
        message_id=event.message.body.mid,
        text="🔍 Введите новый поисковый запрос:",
    )
    await context.set_state(UserSearch.waiting_query)

# ---------------------------------------------------------------------------
# Отмена / сброс
# ---------------------------------------------------------------------------

@users_router.message_callback(
    F.callback.payload == "usr_cancel",
)
async def users_cancel(event: MessageCallback, context: MemoryContext):
    await context.set_state(None)
    await bot.edit_message(
        message_id=event.message.body.mid,
        text="Поиск пользователей отменён.",
    )
    await event.message.answer("Возврат в панель администратора.", attachments=[main_admin()])
    logger.info(f"Admin {event.callback.user.user_id} cancelled user search")