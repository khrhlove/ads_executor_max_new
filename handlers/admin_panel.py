from create_bot import bot, admins
from filters.is_admin import IsAdmin
from keyboards.admin_kb import main_admin
from utils.admins import send_check_eds_appeal, get_sip_statuses, sip_restart
from maxapi import Router, F
from maxapi.types import MessageCreated
from maxapi.context import MemoryContext
from logs.log_collector import get_logger

admin_router = Router()

logger = get_logger("admin_panel")

@admin_router.message_created((F.message.body.text == 'Админ панель') | (F.message.body.text == '/admin'))
async def get_admin_panel(event: MessageCreated):
    await event.message.answer('Готова служить Вам! ❤️', attachments=[main_admin()])

@admin_router.message_created(F.message.body.text == 'Проверить ЕДС')
async def check_eds(event: MessageCreated):
    await bot.send_action(event.message.sender.user_id)
    name = await send_check_eds_appeal(event.message.sender.user_id)
    await event.message.answer(
        f'Дорогой {name}, я все отправила, в течение 4-х минут должна появится отбивка от нашей ЕДСки 😘',
        attachments=[main_admin()]
    )

@admin_router.message_created(F.message.body.text == 'SIP регистрации')
async def get_sip(event: MessageCreated):
    await bot.send_action(event.message.sender.user_id)
    info = await get_sip_statuses()
    await event.message.answer(
        f'Спросила у F2, если нужно что-то перезапустить скажи "Перезапусти название_шлюза" {info}',
        attachments=[main_admin()]
    )

@admin_router.message_created(F.message.body.text.startswith('Перезапусти'))
async def update_sip(event: MessageCreated):
    sip = event.message.body.text.split(' ')
    if len(sip) == 2:
        await bot.send_action(event.message.sender.user_id)
        info = await sip_restart(sip[1])
        await event.message.answer(f'{sip[1]}: {info}', attachments=[main_admin()])
    elif len(sip) == 1:
        await event.message.answer(
            'Ну... А что перезапустить? 🤨\nНапиши "Перезапусти имя_шлюза"',
            attachments=[main_admin()]
        )
    else:
        await event.message.answer(
            'Кажется ты переборщил 🥴, название шлюза пишется одним словом\nНапиши "Перезапусти имя_шлюза"',
            attachments=[main_admin()]
        )
