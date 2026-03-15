from create_bot import bot, logger
from maxapi import Router, F
from maxapi.types import Command, CommandStart, MessageCreated, MessageCallback, InputMedia, Attachment
from maxapi.types.attachments.attachment import ContactAttachmentPayload
from maxapi.context import MemoryContext, StatesGroup, State
from maxapi.enums.parse_mode import ParseMode
from maxapi.enums.chat_type import ChatType
from keyboards.all_kb import (appeal_keyboard_action, appeal_keyboard_menu, appeals_keyboard, apply_with_geo, go_to_ls,
                              comment_add_kb, return_menu, info_kb, cancel_photo)
from filters.is_grand_user import IsGrandUser
from filters.is_user import IsUser
import json
from utils.appeals import (get_appeals_in_work, accept_appeal, cancel_appeal, complete_appeal, get_comment, send_comment,
                           send_geolocation, get_appeal_num, send_photo_to_appeal)
from utils.auth import get_another_user, get_user_info
from conf.configure import appeal_statuses, bot_alert_statuses
from logs.log_collector import get_logger
from handlers.main_menu import main_state

appeal_router = Router()

class Comments(StatesGroup):
    comment = State()
    photo = State()

class AppealWork(StatesGroup):
    accept_geo = State()

logger = get_logger("appeals")

@appeal_router.message_created((F.message.body.text == 'Мои обращения') | (F.message.body.text == '/in_work') | (F.message.body.text == '@id5507240880_2_bot /in_work'), IsGrandUser(), main_state)
async def get_text(event: MessageCreated):
    await event.message.answer('Выберите, какие обращения вы хотите просмотреть',
                               attachments=[appeal_keyboard_menu()])

@appeal_router.message_callback(F.callback.payload.startswith('status'), IsGrandUser())
async def get_appeals_grand(event: MessageCallback, context: MemoryContext):
    logger.info(f'Callback from {event.callback.user.user_id}, body: {event.callback.payload}')
    chosen_status = str(event.callback.payload.split('_')[1])
    data = await context.get_data()
    org_id = data.get("choosen_org_id")
    appeals = await get_appeals_in_work(event, chosen_status, org_id=org_id)
    if appeals != 0 and appeals != 'not_auth':
        for appeal in appeals['data']:
            if appeal['emergency'] == 1:
                appeal_emergency = f"\U00002757 Аварийное обращение {appeal['org_serial']}\n"
            else:
                appeal_emergency = f"\U0001F4DD Обращение: {appeal['org_serial']}\n"
            await event.message.answer(
                f"Статус обращения: {appeal_statuses[appeal['status']]}\n{appeal_emergency}"
                f"\U0001F3E0 Адрес: {appeal['address']}\n\U0001F511 Квартира: {appeal['flat']}\n"
                f"\U0001F9D4 Заявитель: {appeal['resident']}\n"
                f"\U0001F4DE Номер телефона: <code>{appeal['phone']}</code>\n"
                f"\U0001F4CB Описание: {appeal['description']}\n"
                f"\U0001F477 Исполнитель: {appeal['user_execute']}",
                attachments=[appeals_keyboard(appeal, chosen_status)], parse_mode=ParseMode.HTML
            )
    elif appeals == 0:
        await event.message.answer(
            f"У вас нет обращений {bot_alert_statuses[chosen_status]}" if chosen_status == "inwork"
            else f"У вас нет {bot_alert_statuses[chosen_status]} обращений"
        )
    else:
        await bot.send_message(user_id=event.callback.user.user_id, text='Вы не авторизовались, напишите /start и нажмите "Войти"')

@appeal_router.message_callback(F.callback.payload.startswith('status'), IsUser())
async def get_appeals_user(event: MessageCallback, context: MemoryContext):
    logger.info(f'Callback from {event.callback.user.user_id}, body: {event.callback.payload}')
    chosen_status = str(event.callback.payload.split('_')[1])
    data = await context.get_data()
    org_id = data.get("choosen_org_id")
    appeals = await get_appeals_in_work(event, chosen_status, org_id=org_id)
    if appeals != 0 and appeals != 'not_auth':
        for appeal in appeals['data']:
            if appeal['emergency'] == 1:
                appeal_emergency = f"\U00002757 Аварийное обращение {appeal['org_serial']}\n"
            else:
                appeal_emergency = f"\U0001F4DD Обращение: {appeal['org_serial']}\n"
            await bot.send_message(
                user_id=event.callback.user.user_id,
                text=(
                    f"Статус обращения: {appeal_statuses[appeal['status']]}\n{appeal_emergency}"
                    f"\U0001F3E0 Адрес: {appeal['address']}\n\U0001F511 Квартира: {appeal['flat']}\n"
                    f"\U0001F9D4 Заявитель: {appeal['resident']}\n"
                    f"\U0001F4DE Номер телефона: <code>{appeal['phone']}</code>\n"
                    f"\U0001F4CB Описание: {appeal['description']}\n"
                    f"\U0001F477 Исполнитель: {appeal['user_execute']}"
                ),
                attachments=[appeals_keyboard(appeal, chosen_status)],
                parse_mode=ParseMode.HTML,
            )
    elif appeals == 0:
        await event.message.answer(
            f"У вас нет обращений {bot_alert_statuses[chosen_status]}" if chosen_status == "inwork"
            else f"У вас нет {bot_alert_statuses[chosen_status]} обращений"
        )
    else:
        await bot.send_message(user_id=event.callback.user.user_id, text='Вы не авторизовались, напишите /start и нажмите "Войти"')

@appeal_router.message_callback(F.callback.payload.startswith('accept'))
async def accept_appeals(event: MessageCallback, context: MemoryContext):
    """
    Перевод обращения в статус "В работе" из статуса "Новое"
    """
    logger.info(f'Callback from {event.callback.user.user_id}, body: {event.callback.payload}')
    appeal_id = int(event.callback.payload.split('_')[1])
    status = await accept_appeal(appeal_id)
    if status == 200:
        await event.message.reply("\U00002714 - Принято в работу")
        if event.message.recipient.chat_type == ChatType.CHAT:
            await event.message.edit(f"{event.message.body.text}\n\nВзято в работу - {event.callback.user.first_name}",
                                     attachments=[InputMedia('photo/inwork.png'),
                                                  appeal_keyboard_action(appeal_id, appeal_status=2, send_geo=True)])
        else:
            await event.message.edit(f"{event.message.body.text}\n\nСтатус изменен в Макс боте: Взято в работу",
                                     attachments=[InputMedia('photo/inwork.png'),
                                                  appeal_keyboard_action(appeal_id, appeal_status=2, send_geo=True)])
        # Сбрасываем состояние (двойной set_state убран)
        await context.set_state()
    else:
        await event.message.reply('\U000026D4 Заявка была обработана ранее в АДС!')
        await bot.edit_message(message_id=event.message.body.mid,
                               text=f"{event.message.body.text}\n\nЗаявка была обработана ранее в АДС",
                               attachments=[InputMedia('photo/new_appeal.jpg'), appeal_keyboard_action(appeal_id)])

@appeal_router.message_callback(F.callback.payload.startswith('spotted'))
async def on_the_way(event: MessageCallback, context: MemoryContext):
    logger.info(f'Callback from {event.callback.user.user_id}, body: {event.callback.payload}')
    appeal_id = int(event.callback.payload.split('_')[1])
    await context.set_state(AppealWork.accept_geo)
    try:
        await bot.send_message(user_id=event.callback.user.user_id,
                               text="Для установки статуса \"На месте\" нажмите кнопку ниже.",
                               attachments=[apply_with_geo()])
        have_chat = True
    except Exception as e:
        have_chat = False
    if event.message.recipient.chat_type == ChatType.CHAT:
        if have_chat:
            massage_to_del = await event.message.answer("\U00002714 - Подтвердите в личных сообщениях",
                                                        attachments=[go_to_ls()])
        else:
            massage_to_del = await event.message.reply("\U00002714 - Вы не общались со мной в личных сообщениях,"
                                                       " давайте начнем, чтобы я могла отправлять Вам информацию."
                                                       "\nПосле знакомства еще раз нажмите \"На месте\"",
                                                       attachments=[go_to_ls()])
        await context.update_data(msg_to_del=massage_to_del.message.body.mid)
    await context.update_data(appeal_msg=event.message.body.mid, chat_msg=event.callback.user.user_id ,
                              msg_text=event.message.body.text, appeal_id=appeal_id, chat_type=event.chat.type)
    await context.set_state()

@appeal_router.message_callback(F.callback.payload.startswith('cancel'))
async def cancel_appeals(event: MessageCallback):
    logger.info(f'Callback from {event.callback.user.user_id}, body: {event.callback.payload}')
    appeal_id = int(event.callback.payload.split('_')[1])
    status = await cancel_appeal(appeal_id)
    if status == 200:
        await event.message.reply('\U0000274C - Отменено')
        if event.message.recipient.chat_type == ChatType.CHAT:
            await event.message.edit(f"{event.message.body.text}\n\nЗаявка отменена - {event.callback.user.first_name}",
                                     attachments=[InputMedia('photo/cancelled.png'),
                                                  appeal_keyboard_action(appeal_id)])
        else:
            await event.message.edit(f"{event.message.body.text}\n\nСтатус изменен в Макс боте: Отменено",
                                     attachments=[InputMedia('photo/cancelled.png'),
                                                  appeal_keyboard_action(appeal_id)])
    else:
        await event.message.reply('\U000026D4 Заявка была обработана ранее в АДС!')
        await event.message.edit(f"{event.message.body.text}\n\nЗаявка была обработана ранее в АДС",
                                 attachments=[appeal_keyboard_action(appeal_id)])

@appeal_router.message_callback(F.callback.payload.startswith('complete'))
async def complete_appeals(event: MessageCallback):
    logger.info(f"Callback from {event.callback.user.user_id}, body: {event.callback.payload}")
    appeal_id = int(event.callback.payload.split('_')[1])
    status = await complete_appeal(appeal_id)
    if status == 200:
        await event.message.reply('\U0001F44C - Выполнено')
        if event.message.recipient.chat_type == ChatType.CHAT:
            await event.message.edit(f"{event.message.body.text}\n\nЗаявка выполнена - {event.callback.user.first_name}",
                                     attachments=[InputMedia('photo/completed.png'),
                                                  appeal_keyboard_action(appeal_id)])
        else:
            await event.message.edit(f"{event.message.body.text}\n\nСтатус изменен в Макс боте: Завершено",
                                     attachments=[InputMedia('photo/completed.png'),
                                                  appeal_keyboard_action(appeal_id)])
    else:
        await event.message.reply('\U000026D4 Заявка была обработана ранее в АДС!')
        await event.message.edit(f"{event.message.body.text}\n\nЗаявка была обработана ранее в АДС",
                                 attachments=[appeal_keyboard_action(appeal_id)])

@appeal_router.message_callback(F.callback.payload.startswith('comment'))
async def comments_appeal_view(event: MessageCallback):
    logger.info(f'Callback from {event.callback.user.user_id}, body: {event.callback.payload}')
    appeal_id = int(event.callback.payload.split('_')[1])
    message = ""
    messages = await get_comment(appeal_id)
    messages = dict(sorted(messages.items()))
    for key, value in messages.items():
        user_name = await get_another_user(value["user_id"])
        message = f"{message}{user_name['fullName']} {value['created_at']}:\n {value['text']}\n\n"
    if not message:
        message = 'Нет комментариев'
    await event.message.reply(text=message, attachments=[comment_add_kb(appeal_id)])

@appeal_router.message_callback(F.callback.payload.startswith('add_comment'))
async def comments_appeal_add(event: MessageCallback, context: MemoryContext):
    logger.info(f'Callback from {event.callback.user.user_id}, body: {event.callback.payload}')
    appeal_id = int(event.callback.payload.split('_')[2])
    await context.set_state(Comments.comment)
    await context.update_data(comment=appeal_id)
    await event.message.answer(text='Напишите, какой комментарий вы бы хотели отправить')

@appeal_router.message_created(Comments.comment)
async def comments_appeal_receive(event: MessageCreated, context: MemoryContext):
    # ИСПРАВЛЕНО: event.message.body.text вместо event.message.text
    text = event.message.body.text
    data = await context.get_data()
    appeal_id = data.get('comment')
    # user_id = await get_user_info(event.message.sender.user_id)
    data = await context.get_data()
    user_id = data.get("choosen_user_id")
    status = await send_comment(appeal_id, text, user_id)
    if status == 200:
        await event.message.answer('Успешно добавлен комментарий к обращению!')
    else:
        await event.message.answer('Не удалось добавить комментарий, возможно вы использовали запрещенные символы.')
    await context.set_state()

@appeal_router.message_created(F.message.body.attachments[0].type == 'location')
async def apply_appeals(event: MessageCreated, context: MemoryContext):
    logger.info(f'Location from {event.message.sender.user_id}')
    data = await context.get_data()
    user = await get_user_info(event.message.sender.user_id)
    location = event.message.body.attachments[0]
    await send_geolocation(user['id'], location.latitude, location.longitude, data.get("appeal_id"))
    await event.message.answer('Успешно подтверждено!', attachments=[return_menu()])
    appeal_num = await get_appeal_num(data.get("appeal_id"))
    if event.message.recipient.chat_type == ChatType.CHAT:
        await bot.send_message(
            user_id=data.get('chat_msg'),
            text=f"\U0001F3CE {event.callback.user.first_name} - Прибыл на место. Обращение {appeal_num}",
        )
        if not data.get('with_photo'):
            await bot.edit_message(
                message_id=data.get("appeal_msg"),
                text=f"{data.get('msg_text')}\n\nНа месте - {event.callback.user.first_name}",
                attachments=[appeal_keyboard_action(data.get("appeal_id"), appeal_status=2, send_geo=False)]
            )
        else:
            await bot.edit_message(
                message_id=data.get("appeal_msg"),
                text=f"{data.get('msg_text')}\n\nНа месте - {event.callback.user.first_name}",
                attachments=[appeal_keyboard_action(data.get("appeal_id"), appeal_status=2, send_geo=False)]
            )
        try:
            await bot.delete_message(message_id=data.get('msg_to_del'))
        except Exception:
            pass
    else:
        await bot.send_message(
            user_id=data.get("chat_msg"),
            text="\U0001F3CE - Прибыл на место",
        )
        if not data.get('with_photo'):
            await bot.edit_message(
                message_id=data.get("appeal_msg"),
                text=f"{data.get('msg_text')}\n\nВы прибыли на место",
                attachments=[appeal_keyboard_action(data.get("appeal_id"), appeal_status=2, send_geo=False)]
            )
        else:
            await bot.edit_message(
                message_id=data.get("appeal_msg"),
                text=f"{data.get('msg_text')}\n\nВы прибыли на место",
                attachments=[appeal_keyboard_action(data.get("appeal_id"), appeal_status=2, send_geo=False)]
            )
    await context.clear()

@appeal_router.message_callback(Comments.photo, F.callback.payload == 'photo_to_cancel')
async def photo_to_appeal_cancel(event: MessageCallback, context: MemoryContext):
    await event.message.delete()
    await context.set_state()

@appeal_router.message_callback(F.callback.payload.startswith('photo_to'))
async def photo_to_appeal_select(event: MessageCallback, context: MemoryContext):
    appeal_id = event.callback.payload.split('_')[2]
    if appeal_id == 'cancel':
        await event.message.answer(text="Хмм... Не могу отменить, возможно не вы нажали кнопку \"Приложить фото\"")
        return
    await context.set_state(Comments.photo)
    req_msg = await event.message.reply('Отправьте в этот чат фотографии, которые Вы хотите приложить к обращению',
                                        attachments=[cancel_photo()])
    await context.update_data(req_msg=req_msg.message.body.mid, appeal_id=int(appeal_id),
                              msg_to_reply=event.message.body.mid)

@appeal_router.message_created(F.message.body.attachments, Comments.photo)
async def photo_to_appeal_receive(event: MessageCreated, context: MemoryContext):
    data = await context.get_data()
    attachments = event.message.body.attachments
    photo_attachment = None
    for att in attachments:
        if att.type in ('image', 'photo'):
            photo_attachment = att
            break
    if not photo_attachment:
        await event.message.answer('Пожалуйста отправьте фото или нажмите отменить в прошлом сообщении')
        return

    payload = photo_attachment.payload
    # Приоритет: url → token → photo_id
    photo_ref = (
        getattr(payload, 'url', None)
        or getattr(payload, 'token', None)
        or str(getattr(payload, 'photo_id', ''))
    )
    if not photo_ref:
        await event.message.answer('Не удалось получить фото, попробуйте ещё раз')
        return

    await send_photo_to_appeal(data.get('appeal_id'), photo_ref)
    await event.message.reply(text='📷 Фото успешно добавлено!')
    await context.set_state()  # сбрасываем состояние после успеха

@appeal_router.message_created(Comments.photo)
async def photo_to_appeal_wrong(event: MessageCreated, context: MemoryContext):
    await bot.send_message(
        user_id=event.message.sender.user_id,
        text='Пожалуйста отправьте фото или нажмите отменить в прошлом сообщении',
    )