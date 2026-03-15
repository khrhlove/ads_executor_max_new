import asyncio
import datetime
from create_bot import bot, logger
from maxapi import Router, F
from maxapi.types import MessageCreated, MessageCallback
from maxapi.context import MemoryContext, StatesGroup, State
from maxapi.enums.chat_type import ChatType
from filters.is_grand_user import IsGrandUser
from filters.date_formats import time_validate
from keyboards.emergency_kb import (
    main_emergency, emergency_edit, emergency_resource,
    select_house_keyboard, select_all_houses_keyboard, check_data
)
from keyboards.all_kb import main_menu, return_menu
from utils.houses import get_houses, find_house_by_name, get_house_by_id
from utils.emergencies import get_all_emergencies, resource_dict, create_emergency, del_emergency, emoji_resource
from logs.log_collector import get_logger

class MakeEmergency(StatesGroup):
    house = State()
    find_house = State()
    resource = State()
    date_start = State()
    time_start = State()
    date_end = State()
    time_end = State()
    comment = State()
    check_state = State()

emergency_router = Router()

logger = get_logger("emergency")

@emergency_router.message_created(
    (F.message.body.text == 'Аварии') | (F.message.body.text == '/emergency')
)
async def emergency_menu(event: MessageCreated):
    await bot.send_action(event.message.sender.user_id)
    await bot.send_message(
        text='Выберите, что Вы хотите сделать.',
        user_id=event.message.sender.user_id,
        attachments=[main_emergency()]
    )

@emergency_router.message_created(
    (F.message.body.text == 'Активные аварии') | (F.message.body.text == '/acemergency')
)
async def active_emergencies(event: MessageCreated, context: MemoryContext):
    data = await context.get_data()
    org_id = data.get("choosen_org_id")
    emergencies_list = await get_all_emergencies(event.message.sender.user_id, org_id=org_id)
    if emergencies_list:
        for emergency in emergencies_list:
            text = (
                f"Отключенный ресурс - {emoji_resource[emergency['resource_id']['id']]} {emergency['resource_id']['name']}\n\n"
                f"Тип - {'Аварийное' if emergency['type'] == 2 else 'Плановое'}\n\n"
                f"Период - {emergency['date_start']} - {emergency['date_end'] if emergency['date_end'] else 'До устранения'}\n\n"
                f"Описание - {emergency['title']}"
            )
            await event.message.answer(text, attachments=[emergency_edit(emergency['id'])])
    else:
        await event.message.answer("Аварий нет")

@emergency_router.message_callback(F.callback.payload.startswith('emergency_del'), IsGrandUser())
async def delete_emergency(event: MessageCallback):
    emergency_id = event.callback.payload.split('_')[2]
    await del_emergency(emergency_id)
    await bot.edit_message(message_id=event.message.body.mid, text=event.message.body.text)
    await event.message.reply("Авария ликвидирована")

@emergency_router.message_created(
    (F.message.body.text == 'Создать аварию') | (F.message.body.text == '/mkemergency')
)
async def make_emergency_start(event: MessageCreated, context: MemoryContext):
    await bot.send_action(event.message.sender.user_id)
    data = await context.get_data()
    org_id = data.get("choosen_org_id")
    houses = await get_houses(event.message.sender.user_id, org_id=org_id)
    await event.message.answer("Создаем аварию", attachments=[return_menu()])
    if len(houses) > 10:
        await context.set_state(MakeEmergency.find_house)
        await event.message.answer(
            'В организации слишком много домов!\n\nПожалуйста, напишите, какой адрес Вы ищите, '
            'а я попробую его найти. \U0001F50D\n\nЕсли нужно создать аварию по всем домам, '
            'то нажмите на кнопку ниже.',
            attachments=[select_all_houses_keyboard()]
        )
        await context.update_data(houses_list=houses)
        return
    await asyncio.sleep(1)
    await event.message.answer(
        'Для создания аварии укажите адреса из списка:',
        attachments=[select_house_keyboard(houses)]
    )
    await context.set_state(MakeEmergency.house)

@emergency_router.message_created(F.message.body.text, MakeEmergency.find_house)
async def emergency_find_house(event: MessageCreated, context: MemoryContext):
    requested_address = event.message.body.text
    user_id = event.message.sender.user_id
    predicted_houses = await find_house_by_name(requested_address, user_id=user_id)
    if not predicted_houses:
        await event.message.answer(
            '❌ Ничего не найдено. Попробуйте написать адрес иначе.\n\n'
            'Если не получается — возможно компания не обслуживает нужный Вам дом.',
            attachments=[select_all_houses_keyboard()]
        )
        return
    await event.message.answer(
        'Вот похожие адреса, выберите один:',
        attachments=[select_house_keyboard(predicted_houses, predicted=True)]
    )
    await context.set_state(MakeEmergency.house)

@emergency_router.message_callback(F.callback.payload == 'house_all', MakeEmergency.find_house)
async def emergency_all_houses(event: MessageCallback, context: MemoryContext):
    await bot.edit_message(message_id=event.message.body.mid, text='Вы указали все дома')
    await context.update_data(house='all', house_name='all', user_id=event.callback.user.user_id )
    await bot.send_action(event.callback.user.user_id )
    await asyncio.sleep(2)
    await event.message.answer('Выберите услугу, по которой создается авария.', attachments=[emergency_resource()])
    await context.set_state(MakeEmergency.resource)

@emergency_router.message_callback(F.callback.payload == 'not_found', MakeEmergency.house)
async def emergency_not_found(event: MessageCallback, context: MemoryContext):
    await context.set_state(MakeEmergency.find_house)
    await bot.delete_message(message_id=event.message.body.mid)
    await event.message.answer(
        'Попробуйте написать адрес еще раз.\n\nЕсли не получается, то возможно компания не '
        'обслуживает нужный Вам дом.'
    )

@emergency_router.message_callback(F.callback.payload.startswith('house'), MakeEmergency.house)
async def emergency_select_house(event: MessageCallback, context: MemoryContext):
    house_id = event.callback.payload.split('_')[1]
    if house_id == 'all':
        await bot.edit_message(message_id=event.message.body.mid, text='Вы указали все дома')
        house_name = 'all'
    else:
        house_info = await get_house_by_id(house_id)
        house_name = house_info['data']['address']
        house_list = {house_name: house_id}
        await bot.edit_message(
            message_id=event.message.body.mid,
            text=f'Вы выбрали адрес - {house_name}',
            attachments=[select_house_keyboard(house_list, predicted='selected')]
        )
    await context.update_data(house=house_id, house_name=house_name, user_id=event.callback.user.user_id )
    await bot.send_action(event.callback.user.user_id )
    await asyncio.sleep(1)
    await event.message.answer('Выберите услугу, по которой создается авария.', attachments=[emergency_resource()])
    await context.set_state(MakeEmergency.resource)

@emergency_router.message_callback(F.callback.payload.startswith('resource'), MakeEmergency.resource)
async def emergency_select_resource(event: MessageCallback, context: MemoryContext):
    service_id = event.callback.payload.split('_')[1]
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=f'Вы выбрали вид услуги - {resource_dict[int(service_id)]}'
    )
    await context.update_data(resource=service_id)
    await bot.send_action(event.callback.user.user_id )
    await asyncio.sleep(1)
    # Простой выбор даты текстом вместо календаря
    await event.message.answer('Укажите дату ввода аварии в формате ГГГГ-ММ-ДД (например 2025-01-15):')
    await context.set_state(MakeEmergency.date_start)

@emergency_router.message_created(F.message.body.text, MakeEmergency.date_start)
async def emergency_date_start(event: MessageCreated, context: MemoryContext):
    import re
    text = event.message.body.text.strip()
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', text):
        await event.message.answer('Неверный формат даты, укажите в формате ГГГГ-ММ-ДД (например 2025-01-15)')
        return
    await event.message.answer(f'Авария будет отображаться с {text}')
    await context.update_data(date_start=text)
    await bot.send_action(event.message.sender.user_id)
    await asyncio.sleep(1)
    await event.message.answer('Укажите время ввода аварии в формате ЧЧ:ММ (например 10:30):')
    await context.set_state(MakeEmergency.time_start)

@emergency_router.message_created(F.message.body.text, MakeEmergency.time_start)
async def emergency_time_start(event: MessageCreated, context: MemoryContext):
    if not await time_validate(event.message.body.text):
        await event.message.answer('Неверный формат времени, укажите в формате ЧЧ:ММ (например 12:30)')
        return
    await event.message.answer(f'Время ввода {event.message.body.text}')
    await context.update_data(time_start=event.message.body.text)
    await bot.send_action(event.callback.user.user_id )
    await asyncio.sleep(1)
    await event.message.answer('Укажите дату завершения аварийных работ в формате ГГГГ-ММ-ДД:')
    await context.set_state(MakeEmergency.date_end)

@emergency_router.message_created(F.message.body.text, MakeEmergency.date_end)
async def emergency_date_end(event: MessageCreated, context: MemoryContext):
    import re
    text = event.message.body.text.strip()
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', text):
        await event.message.answer('Неверный формат даты, укажите в формате ГГГГ-ММ-ДД')
        return
    data = await context.get_data()
    data_start = datetime.datetime.strptime(data.get('date_start'), '%Y-%m-%d')
    date_end = datetime.datetime.strptime(text, '%Y-%m-%d')
    if data_start > date_end:
        await event.message.answer(
            'Дата завершения не может быть раньше даты ввода аварии, укажите дату заново:'
        )
        return
    await event.message.answer(f'Авария будет ликвидирована {text}')
    await context.update_data(date_end=text)
    await bot.send_action(event.message.sender.user_id)
    await asyncio.sleep(1)
    await event.message.answer('Укажите время ликвидации в формате ЧЧ:ММ:')
    await context.set_state(MakeEmergency.time_end)

@emergency_router.message_created(F.message.body.text, MakeEmergency.time_end)
async def emergency_time_end(event: MessageCreated, context: MemoryContext):
    if not await time_validate(event.message.body.text):
        await event.message.answer('Неверный формат времени, укажите в формате ЧЧ:ММ (например 12:30)')
        return
    await event.message.answer(f'Время конца {event.message.body.text}')
    await context.update_data(time_end=event.message.body.text)
    await bot.send_action(event.message.sender.user_id)
    await asyncio.sleep(1)
    await event.message.answer('Опишите причину отключения:')
    await context.set_state(MakeEmergency.comment)

@emergency_router.message_created(F.message.body.text, MakeEmergency.comment)
async def emergency_comment(event: MessageCreated, context: MemoryContext):
    data = await context.get_data()
    house_name = "Все дома" if data.get("house_name") == 'all' else data.get("house_name")
    caption = (
        f'Пожалуйста, проверьте все ли верно:\n\n'
        f'<b>Адрес</b>: {house_name}\n'
        f'<b>Отключаемый ресурс</b>: {resource_dict[int(data.get("resource"))]}\n'
        f'<b>Период с</b>: {data.get("date_start")} {data.get("time_start")}\n'
        f'<b>Период по</b>: {data.get("date_end")} {data.get("time_end")}\n'
        f'<b>Описание</b>: {event.message.body.text}\n'
    )
    await context.update_data(comment=event.message.body.text)
    await event.message.answer(text=caption, attachments=[check_data()])
    await context.set_state(MakeEmergency.check_state)

@emergency_router.message_callback(F.callback.payload == 'correct', MakeEmergency.check_state)
async def emergency_confirm(event: MessageCallback, context: MemoryContext):
    data = await context.get_data()
    json_data = {}
    house_id = data.get("house")
    if house_id == "all":
        json_data['house_all'] = 1
    else:
        json_data['houses'] = [house_id]
    json_data['date_start'] = f'{data.get("date_start")} {data.get("time_start")}:00'
    json_data['date_end'] = f'{data.get("date_end")} {data.get("time_end")}:00'
    json_data['title'] = data.get("comment")
    json_data['resource_id'] = int(data.get("resource"))
    num_appeal = await create_emergency(json_data, event.callback.user.user_id)
    await bot.edit_message(message_id=event.message.body.mid, text=event.message.body.text)
    logger.info(f"User {event.callback.user.user_id } created emergency {num_appeal}")
    await event.message.answer("Благодарю за создание аварии.", attachments=[main_menu()])
    await context.clear()

@emergency_router.message_callback(F.callback.payload == 'incorrect', MakeEmergency.check_state)
async def emergency_restart(event: MessageCallback, context: MemoryContext):
    await bot.edit_message(message_id=event.message.body.mid, text=event.message.body.text)
    data = await context.get_data()
    org_id = data.get("choosen_org_id")
    houses = await get_houses(event.callback.user.user_id, org_id=org_id)
    if len(houses) > 10:
        await context.set_state(MakeEmergency.find_house)
        await event.message.answer(
            'В организации слишком много домов! Напишите адрес для поиска.',
            attachments=[select_all_houses_keyboard()]
        )
        await context.update_data(houses_list=houses)
        return
    await event.message.answer(
        'Для создания аварии укажите адрес из списка:',
        attachments=[select_house_keyboard(houses)]
    )
    await context.set_state(MakeEmergency.house)
