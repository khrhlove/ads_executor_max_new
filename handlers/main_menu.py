from maxapi import Router, F
from maxapi.types import Command, CommandStart, MessageCreated, MessageCallback, InputMedia, Attachment
from maxapi.types.attachments.attachment import ContactAttachmentPayload
from maxapi.context import MemoryContext, StatesGroup, State
from maxapi.enums.parse_mode import ParseMode
from filters.is_grand_user import IsGrandUser
from keyboards.all_kb import start_keyboard, main_menu
from utils.auth import registration, get_permission
from utils.guides import guide_send, guide_pages
from keyboards.guide_kb import guide_keyboard
from utils.notify import notify_configure, notify_switcher
from conf.configure import support_number, adm_chat
from filters.is_user import IsUser
from create_bot import bot
from logs.log_collector import get_logger

menu_router = Router()

main_state = State()

logger = get_logger("main_menu")

@menu_router.message_created(Command('main') | (F.message.body.text.lower() == 'главное меню'), IsGrandUser())
async def return_to_main(event: MessageCreated, context: MemoryContext) -> None:
    await context.set_state(main_state)
    await event.message.reply('Выберите действие!', attachments=[main_menu()])
