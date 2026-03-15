import asyncio
from create_bot import bot, logger
from maxapi import Router, F
from maxapi.types import MessageCreated, MessageCallback
from maxapi.context import MemoryContext, StatesGroup, State
from keyboards.mk_appeal import check_data, cancel_photo, select_house_keyboard
from keyboards.all_kb import main_menu, return_menu
from utils.houses import get_houses, get_house_by_id, find_house_by_name
from utils.auth import get_user_info
from utils.appeals import save_appeal
from logs.log_collector import get_logger
from handlers.main_menu import main_state

class MakeAppeal(StatesGroup):
    house = State()
    find_house = State()
    flat = State()
    fio = State()
    body = State()
    porch = State()
    floor = State()
    photo = State()
    check_state = State()

mkappeal_router = Router()

logger = get_logger("mkappeal")

@mkappeal_router.message_created((F.message.body.text == 'Создать обращение') | (F.message.body.text == '/mkappeal'), main_state)
async def make_appeal_start(event: MessageCreated, context: MemoryContext):
    await bot.send_action(event.message.sender.user_id)
    houses = await get_houses(event.message.sender.user_id)
    if len(houses) > 10:
        await context.set_state(MakeAppeal.find_house)
        await event.message.answer(
            'В организации слишком много домов!\n\nПожалуйста, напишите, какой адрес вы ищите, '
            'а я попробую его найти. \U0001F50D',
            attachments=[return_menu()]
        )
        await context.update_data(houses_list=houses)
        return
    await asyncio.sleep(2)
    await event.message.answer(
        'Для создания заявки укажите адрес из списка:',
        attachments=[select_house_keyboard(houses)]
    )
    await context.set_state(MakeAppeal.house)

@mkappeal_router.message_created(F.message.body.text, MakeAppeal.find_house)
async def find_house_step(event: MessageCreated, context: MemoryContext):
    requested_address = event.message.body.text
    user_id = event.message.sender.user_id
    predicted_houses = await find_house_by_name(requested_address, user_id=user_id)
    if not predicted_houses:
        await event.message.answer(
            '❌ Ничего не найдено. Попробуйте уточнить адрес.'
        )
        return
    await event.message.answer(
        'Вот похожие адреса, выберите один:',
        attachments=[select_house_keyboard(predicted_houses, predicted=True)]
    )
    await context.set_state(MakeAppeal.house)

@mkappeal_router.message_callback(F.callback.payload == 'not_found', MakeAppeal.house)
async def not_found_house(event: MessageCallback, context: MemoryContext):
    await context.set_state(MakeAppeal.find_house)
    await bot.delete_message(message_id=event.message.body.mid)
    await event.message.answer(
        'Попробуйте написать адрес еще раз.\n\nЕсли не получается, то возможно компания не '
        'обслуживает нужный Вам дом.'
    )

@mkappeal_router.message_callback(F.callback.payload.startswith('house'), MakeAppeal.house)
async def select_house(event: MessageCallback, context: MemoryContext):
    house_id = event.callback.payload.split('_')[1]
    house_info = await get_house_by_id(house_id)
    house_name = house_info['data']['address']
    house_list = {house_name: house_id}
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=f'Вы выбрали адрес - {house_name}',
        attachments=[select_house_keyboard(house_list)]
    )
    await context.update_data(house=house_id, house_name=house_name, user_id=event.callback.user.user_id )
    await bot.send_action(event.callback.user.user_id )
    await asyncio.sleep(2)
    await event.message.answer('Хорошо!\n\nНапишите номер своей квартиры/помещения:')
    await context.set_state(MakeAppeal.flat)

@mkappeal_router.message_created(F.message.body.text, MakeAppeal.flat)
async def enter_flat(event: MessageCreated, context: MemoryContext):
    await context.update_data(flat=event.message.body.text)
    await bot.send_action(event.message.sender.user_id)
    await asyncio.sleep(2)
    await event.message.answer('Пожалуйста, напишите, как Вас зовут:')
    await context.set_state(MakeAppeal.fio)

@mkappeal_router.message_created(F.message.body.text, MakeAppeal.fio)
async def enter_fio(event: MessageCreated, context: MemoryContext):
    await context.update_data(fio=event.message.body.text)
    await bot.send_action(event.message.sender.user_id)
    await asyncio.sleep(2)
    await event.message.answer('Расскажите, что у Вас случилось:')
    await context.set_state(MakeAppeal.body)

@mkappeal_router.message_created(F.message.body.text, MakeAppeal.body)
async def enter_body(event: MessageCreated, context: MemoryContext):
    await context.update_data(body=event.message.body.text)
    await bot.send_action(event.message.sender.user_id)
    await asyncio.sleep(2)
    await event.message.answer('Какой у Вас номер подъезда:')
    await context.set_state(MakeAppeal.porch)

@mkappeal_router.message_created(F.message.body.text, MakeAppeal.porch)
async def enter_porch(event: MessageCreated, context: MemoryContext):
    await context.update_data(porch=event.message.body.text)
    await bot.send_action(event.message.sender.user_id)
    await asyncio.sleep(2)
    await event.message.answer('Какой у Вас номер этажа:')
    await context.set_state(MakeAppeal.floor)

@mkappeal_router.message_created(F.message.body.text, MakeAppeal.floor)
async def enter_floor(event: MessageCreated, context: MemoryContext):
    await context.update_data(floor=event.message.body.text)
    await bot.send_action(event.message.sender.user_id)
    await asyncio.sleep(2)
    await event.message.answer(
        'Приложите фото к обращению, либо нажмите без фото',
        attachments=[cancel_photo()]
    )
    await context.set_state(MakeAppeal.photo)

@mkappeal_router.message_created(F.message.body.attachments, MakeAppeal.photo)
async def receive_photo(event: MessageCreated, context: MemoryContext):
    attachments = event.message.body.attachments
    photo_attachment = None
    for att in attachments:
        if att.type in ('image', 'photo'):
            photo_attachment = att
            break
    if not photo_attachment:
        await context.set_state()
        return
    photo_id = str(photo_attachment.payload.token or '')
    await context.update_data(photo=photo_id)
    data = await context.get_data()
    house_name_info = await get_house_by_id(data.get("house"))
    house_name = house_name_info['data']['address']
    caption = (
        f'Пожалуйста, проверьте все ли верно:\n\n'
        f'<b>Ваш адрес</b>: {house_name}\n'
        f'<b>Помещение</b>: {data.get("flat")}\n'
        f'<b>Подъезд</b>: {data.get("porch")}\n'
        f'<b>Этаж</b>: {data.get("floor")}\n'
        f'<b>ФИО</b>: {data.get("fio")}\n'
        f'<b>Текст обращения</b>: {data.get("body")}'
    )
    await event.message.answer(text=caption, attachments=[check_data()])
    await context.set_state(MakeAppeal.check_state)

@mkappeal_router.message_callback(F.callback.payload == 'photo_cancel', MakeAppeal.photo)
async def skip_photo(event: MessageCallback, context: MemoryContext):
    await context.update_data(photo=None)
    data = await context.get_data()
    house_name_info = await get_house_by_id(data.get("house"))
    house_name = house_name_info['data']['address']
    caption = (
        f'Пожалуйста, проверьте все ли верно:\n\n'
        f'<b>Ваш адрес</b>: {house_name}\n'
        f'<b>Помещение</b>: {data.get("flat")}\n'
        f'<b>Подъезд</b>: {data.get("porch")}\n'
        f'<b>Этаж</b>: {data.get("floor")}\n'
        f'<b>ФИО</b>: {data.get("fio")}\n'
        f'<b>Текст обращения</b>: {data.get("body")}'
    )
    await event.message.answer(text=caption, attachments=[check_data()])
    await context.set_state(MakeAppeal.check_state)

@mkappeal_router.message_callback(F.callback.payload == 'correct', MakeAppeal.check_state)
async def save_appeal_handler(event: MessageCallback, context: MemoryContext):
    data = await context.get_data()
    user = await get_user_info(event.callback.user.user_id)
    org_id = data.get("choosen_org_id") or user["org_id"]
    json_data = {
        "org_id": org_id,
        "house_id": data.get("house"),
        "room": str(data.get("flat")),
        "resident_phone": user["phone"],
        "resident_id": data.get("fio"),
        "description": data.get("body"),
        "registration_type": 5,
        "porch": data.get("porch"),
        "floor": data.get("floor")
    }
    if data.get('photo'):
        num_appeal = await save_appeal(json_data, data.get('photo'))
    else:
        num_appeal = await save_appeal(json_data)
    logger.info(f"Has been created appeal by user {event.message.sender.user_id} with num {num_appeal}")
    await bot.edit_message(message_id=event.message.body.mid, text=event.message.body.text)
    await event.message.answer(
        f"Благодарю за создание обращения, номер обращения: {num_appeal}. Ожидайте специалиста!",
        attachments=[main_menu()]
    )
    await context.clear()
    await context.set_state(main_state)

@mkappeal_router.message_callback(F.callback.payload == 'incorrect', MakeAppeal.check_state)
async def restart_appeal(event: MessageCallback, context: MemoryContext):
    await bot.edit_message(message_id=event.message.body.mid, text=event.message.body.text)
    houses = await get_houses(event.message.sender.user_id)
    if len(houses) > 10:
        await context.set_state(MakeAppeal.find_house)
        await event.message.answer(
            'В организации слишком много домов! Напишите адрес для поиска.'
        )
        await context.update_data(houses_list=houses)
        return
    await event.message.answer(
        'Для создания заявки укажите адрес из списка:',
        attachments=[select_house_keyboard(houses)]
    )
    await context.set_state(MakeAppeal.house)
