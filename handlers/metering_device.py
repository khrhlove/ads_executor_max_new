import asyncio
from create_bot import bot, logger
from maxapi import Router, F
from maxapi.types import MessageCreated, MessageCallback
from maxapi.context import MemoryContext, StatesGroup, State
from keyboards.metering_kb import main_metering_device_keyboard, select_metering_device_keyboard, check_data
from keyboards.all_kb import main_menu
from utils.meterings import get_account_devices, get_metering_device, send_metering_score, emoji_resource
from logs.log_collector import get_logger

class ScoreMetering(StatesGroup):
    account_num = State()
    model_device = State()
    score_data = State()
    score_date = State()
    check_state = State()

metering_router = Router()

logger = get_logger("metering")

@metering_router.message_created(
    (F.message.body.text == 'Счетчики') | (F.message.body.text == '/metering')
)
async def metering_menu(event: MessageCreated):
    await event.message.answer(
        'Выберите, что вы хотите сделать.',
        attachments=[main_metering_device_keyboard()]
    )

@metering_router.message_created(
    (F.message.body.text == 'Передать показания') | (F.message.body.text == '/scmetering')
)
async def score_metering_start(event: MessageCreated, context: MemoryContext):
    await bot.send_action(event.message.sender.user_id)
    await event.message.answer('Укажите лицевой счет')
    await context.set_state(ScoreMetering.account_num)

@metering_router.message_created(F.message.body.text, ScoreMetering.account_num)
async def enter_account(event: MessageCreated, context: MemoryContext):
    await bot.send_action(event.message.sender.user_id)
    devices = await get_account_devices(event.message.sender.user_id, event.message.body.text)
    await context.update_data(account_num=event.message.body.text)
    if devices:
        text = 'Выберите счетчик:'
        for device in devices:
            text += (
                f"\n\n<b>Номер:</b> {device['MeteringDeviceNumber']}\n"
                f"<b>Модель:</b> {device['MeteringDeviceModel'] if device['MeteringDeviceModel'] else 'Не указано'}\n"
                f"<b>Ресурс:</b> {emoji_resource[device['MunicipalResourceType']['id']]} "
                f"{device['MunicipalResourceType']['name']}"
            )
        await event.message.answer(text, attachments=[select_metering_device_keyboard(devices)])
        await context.set_state(ScoreMetering.model_device)
    else:
        await event.message.answer(
            'Не найдено счетчиков \U0001F914\n'
            'Возможно Вы неправильно указали номер лицевого счета, попробуйте снова.'
        )

@metering_router.message_callback(F.callback.payload.startswith('metering'), ScoreMetering.model_device)
async def select_device(event: MessageCallback, context: MemoryContext):
    device_id = event.callback.payload.split('_')[1]
    await bot.send_action(event.callback.user.user_id )
    await context.update_data(model_device=device_id)
    await event.message.answer('Введите показание:')
    await context.set_state(ScoreMetering.score_data)

@metering_router.message_created(F.message.body.text, ScoreMetering.score_data)
async def enter_score(event: MessageCreated, context: MemoryContext):
    await bot.send_action(event.callback.user.user_id )
    await context.update_data(score_data=event.message.body.text)
    await event.message.answer(
        'Укажите дату снятия показания в формате ГГГГ-ММ-ДД (например 2025-01-15):'
    )
    await context.set_state(ScoreMetering.score_date)

@metering_router.message_created(F.message.body.text, ScoreMetering.score_date)
async def enter_score_date(event: MessageCreated, context: MemoryContext):
    import re
    text = event.message.body.text.strip()
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', text):
        await event.message.answer('Неверный формат даты, укажите в формате ГГГГ-ММ-ДД')
        return
    data = await context.get_data()
    device_info = await get_metering_device(data.get('model_device'))
    caption = (
        f"Пожалуйста, проверьте все ли верно:\n\n"
        f"<b>\U0001F464 Лицевой счет</b>: {data.get('account_num')}\n"
        f"<b>\U0001F4CF Счетчик</b>: {emoji_resource[device_info['MunicipalResourceType']['id']]} "
        f"{device_info['MeteringDeviceNumber']}\n"
        f"<b>\U0001F4C6 Дата снятия:</b> {text}\n"
        f"<b>\U0001F522 Показание</b>: {data.get('score_data')}"
    )
    await context.update_data(score_date=text)
    await event.message.answer(text=caption, attachments=[check_data()])
    await context.set_state(ScoreMetering.check_state)

@metering_router.message_callback(F.callback.payload == 'correct', ScoreMetering.check_state)
async def confirm_score(event: MessageCallback, context: MemoryContext):
    data = await context.get_data()
    json_data = {
        "meteringDeviceId": data.get('model_device'),
        "Value": data.get('score_data'),
        "date": data.get('score_date')
    }
    num_appeal = await send_metering_score(json_data)
    await bot.edit_message(message_id=event.message.body.mid, text=event.message.body.text)
    logger.info(f"User {event.callback.user.user_id } sent metering score")
    await event.message.answer("Показания успешно переданы \U0001F44D", attachments=[main_menu()])
    await context.clear()

@metering_router.message_callback(F.callback.payload == 'incorrect', ScoreMetering.check_state)
async def restart_score(event: MessageCallback, context: MemoryContext):
    await bot.edit_message(message_id=event.message.body.mid, text=event.message.body.text)
    await bot.send_action(event.callback.user.user_id )
    await event.message.answer('Укажите лицевой счет')
    await context.set_state(ScoreMetering.account_num)
