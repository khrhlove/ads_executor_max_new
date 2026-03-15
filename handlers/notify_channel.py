# handlers/notify_channel.py
import re

from maxapi import Router
from maxapi.types import BotStarted, MessageCreated
from maxapi.context import MemoryContext
from maxapi.filters import F
from maxapi.enums.parse_mode import ParseMode
from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types import RequestContactButton, LinkButton

from filters.is_dialog import FilterDialogChat
from logs.log_collector import get_logger
# from states.ads_recovery import NotifyChannelState  # или создай NotifyState
from utils.auth import (
    registration,
    get_ads_users_by_phone,
)
from maxapi.context import StatesGroup, State


class NotifyChannelState(StatesGroup):
    waiting_for_contact = State()

logger = get_logger("notify_channel")
router = Router()

NOTIFY_CHANNEL_LINK = "https://max.ru/join/_xUAjad1tSNVWfoubNzjKAi-KE-57aXexBIcUObdvu8"


# ── Вспомогательные функции ──────────────────────────────────────────────────

def _start_keyboard():
    builder = InlineKeyboardBuilder()
    builder.row(RequestContactButton(text="Поделиться контактом\U0001F4DE"))
    return builder.as_markup()


def _channel_keyboard() -> object:
    builder = InlineKeyboardBuilder()
    builder.row(LinkButton(
        text='Перейти в канал "Уведомления АДС365"',
        url=NOTIFY_CHANNEL_LINK,
    ))
    return builder.as_markup()


def _extract_phone(event: MessageCreated) -> str | None:
    """Извлекает номер телефона из вложения контакта через vcf_info."""
    attachments = (event.message.body.attachments or []) if event.message.body else []
    for att in attachments:
        if att.type == "contact" and att.payload and hasattr(att.payload, "vcf_info") and att.payload.vcf_info:
            for pattern in (
                r"TEL;TYPE=(?:cell|CELL):(\+?\d+)",
                r"TEL;CELL:(\+?\d+)",
                r"TEL:(\+?\d+)",
            ):
                m = re.search(pattern, att.payload.vcf_info)
                if m:
                    return m.group(1)
    return None


# ── Шаг 1: пользователь перешёл по deeplink подписки на канал ────────────────
@router.bot_started(F.payload == "subscribe_notification_channel", FilterDialogChat())
async def notify_start(event: BotStarted, context: MemoryContext) -> None:
    """
    Обработчик deeplink подписки на канал уведомлений.
    Запрашивает контакт пользователя.
    """
    user_id = event.user.user_id
    first_name = getattr(event.user, "first_name", "") or ""

    logger.info(f"notify_start: user_id={user_id}, name={first_name}")

    await event.bot.send_message(
        chat_id=event.chat_id,
        text=(
            f"Здравствуйте, <b>{first_name}</b>! 👋\n\n"
            "Для подписки на канал <b>«Уведомления АДС365»</b> необходимо "
            "подтвердить ваш номер телефона.\n\n"
            "Пожалуйста, поделитесь вашим контактом:"
        ),
        parse_mode=ParseMode.HTML,
        attachments=[_start_keyboard()],
    )
    await context.set_state(NotifyChannelState.waiting_for_contact)

# ── Шаг 2: пользователь поделился контактом ──────────────────────────────────
@router.message_created(NotifyChannelState.waiting_for_contact, FilterDialogChat())
async def handle_notify_contact(event: MessageCreated, context: MemoryContext) -> None:
    phone = _extract_phone(event)
    if not phone:
        return

    user_id = event.message.sender.user_id
    logger.info(f"handle_notify_contact: user_id={user_id}, phone={phone}")

    ads_users = await get_ads_users_by_phone(phone)

    if not ads_users:
        await event.message.answer(
            text=(
                "Извините, ваш номер телефона не зарегистрирован в сервисе АДС365.\n\n"
                "Сначала вам необходимо добавить учётную запись с вашим номером телефона "
                "в сервис АДС365 в раздел <b>Пользователи</b>."
            ),
            parse_mode=ParseMode.HTML,
        )
        await context.set_state(None)
        return

    orgs = _build_orgs_info(ads_users)

    if len(orgs) > 1:
        await event.message.answer(
            text=(
                "Извините, нам не удалось вас идентифицировать.\n\n"
                "Обратитесь в службу поддержки АДС365 по телефону "
                "<b>8-800-550-39-94</b> или на электронную почту "
                "<b>admin@ads365.ru</b>"
            ),
            parse_mode=ParseMode.HTML,
        )
        await context.set_state(None)
        return

    try:
        status, user_name, users = await registration(event)
        logger.info(f"notify_contact: registration status={status} user_id={user_id}")
    except Exception as e:
        logger.error(f"notify_contact: registration error user_id={user_id}: {e}")

    await event.message.answer(
        text=(
            "✅ Ваш номер подтверждён!\n\n"
            "Нажмите кнопку ниже, чтобы перейти в канал уведомлений:"
        ),
        parse_mode=ParseMode.HTML,
        attachments=[_channel_keyboard()],
    )
    await context.set_state(None)

# ── Вспомогательная функция построения списка орг ───────────────────────────
def _build_orgs_info(ads_users: list[dict]) -> list[dict]:
    """
    Строит список уникальных организаций из списка пользователей АДС.
    Каждый элемент: {"org_id": ..., "user_id": ..., "short_name": ...}
    """
    seen = set()
    result = []
    for user in ads_users:
        org_id = user.get("org_id")
        if org_id is None or org_id in seen:
            continue
        seen.add(org_id)
        short_name = (user.get("orgs") or [{}])[0].get("ShortName") or str(org_id)
        result.append({
            "org_id": org_id,
            "user_id": user.get("id"),
            "short_name": short_name,
        })
    return result