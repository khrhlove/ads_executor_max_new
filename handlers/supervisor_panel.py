import re
from create_bot import bot
from maxapi import Router, F
from maxapi.types import MessageCreated, MessageCallback
from maxapi.context import MemoryContext, StatesGroup, State
from filters.is_supervisor import IsSuperVisor
from filters.date_formats import check_date_time_shift_format, is_start_before_end
from utils.supervisors import get_dispatch, make_shift_event, get_shifts_today, SHIFT_TYPES
from keyboards.supervisor_kb import (
    main_supervisor, main_shifts, dispatch_selector, shift_type, shift_confirm
)
from logs.log_collector import get_logger

supervisor_router = Router()
logger = get_logger("sv_panel")


class MakeShift(StatesGroup):
    surname = State()
    dispatch_select = State()
    shift_type_selector = State()
    shift_start = State()
    shift_end = State()
    shift_correct = State()


class ViewShift(StatesGroup):
    surname = State()
    date_select = State()


# ─── Вход в режим супервайзера ───────────────────────────────────────────────

@supervisor_router.message_created(
    (F.message.body.text == 'Супервайзер') | (F.message.body.text == '/supervisor'),
    IsSuperVisor()
)
async def get_text(event: MessageCreated):
    await bot.send_action(event.message.sender.user_id)
    await event.message.answer(
        'Работаем в режиме супервайзера ❤',
        attachments=[main_supervisor()]
    )


# ─── Меню смен ───────────────────────────────────────────────────────────────

@supervisor_router.message_callback(
    F.callback.payload == 'sv_shifts_menu',
    IsSuperVisor()
)
async def shifts_main(event: MessageCallback):
    logger.info(f"sv_shifts_menu from {event.callback.user.user_id}")
    await event.message.answer(
        'Режим редактирования смен Диспетчеров ❤',
        attachments=[main_shifts()]
    )


# ─── СОЗДАНИЕ СМЕНЫ ──────────────────────────────────────────────────────────

@supervisor_router.message_created(
    (F.message.body.text == 'Создать смену') | (F.message.body.text == '/makeshift'),
    IsSuperVisor()
)
async def make_shift(event: MessageCreated, context: MemoryContext):
    await bot.send_action(event.message.sender.user_id)
    await event.message.answer('Напишите фамилию нужного диспетчера 😊')
    await context.set_state(MakeShift.surname)


@supervisor_router.message_created(F.message.body.text, MakeShift.surname)
async def find_dispatcher_make(event: MessageCreated, context: MemoryContext):
    await bot.send_action(event.message.sender.user_id)
    dispatch_id, dispatch_name = await get_dispatch(event.message.body.text)
    if dispatch_id:
        await context.update_data(dispatch_id=dispatch_id, dispatch_name=dispatch_name)
        await event.message.answer(
            "Вот кого я нашла, нажмите, если хотите добавить смену этому диспетчеру",
            attachments=[dispatch_selector(dispatch_id, dispatch_name)]
        )
        await context.set_state(MakeShift.dispatch_select)
    else:
        await event.message.answer("Никого не нашла, попробуйте написать фамилию снова.")


@supervisor_router.message_callback(F.callback.payload.startswith('dispatch'), MakeShift.dispatch_select)
async def select_dispatcher(event: MessageCallback, context: MemoryContext):
    dispatch_id = event.callback.payload.split('_')[1]
    if dispatch_id == 'cancel':
        await event.message.answer('Напишите фамилию нужного диспетчера 😊')
        await context.set_state(MakeShift.surname)
        return
    await bot.send_action(event.callback.user.user_id)
    await event.message.answer("Выберите тип смены", attachments=[shift_type()])
    await context.set_state(MakeShift.shift_type_selector)


@supervisor_router.message_callback(F.callback.payload.startswith('shift'), MakeShift.shift_type_selector)
async def select_shift_type(event: MessageCallback, context: MemoryContext):
    shift_id = event.callback.payload.split('_')[1]
    await context.update_data(shift=shift_id)
    await bot.send_action(event.callback.user.user_id)
    await event.message.answer("Напишите дату и время начала смены в формате ГГГГ-ММ-ДД ЧЧ:ММ")
    await context.set_state(MakeShift.shift_start)


@supervisor_router.message_created(F.message.body.text, MakeShift.shift_start)
async def enter_shift_start(event: MessageCreated, context: MemoryContext):
    await bot.send_action(event.message.sender.user_id)
    if await check_date_time_shift_format(event.message.body.text):
        await context.update_data(start=event.message.body.text)
        date_part = event.message.body.text.split(' ')[0]
        await context.update_data(date=date_part)
        await event.message.answer("Напишите дату и время конца смены в формате ГГГГ-ММ-ДД ЧЧ:ММ")
        await context.set_state(MakeShift.shift_end)
    else:
        await event.message.answer("Неверный формат даты, попробуйте еще раз.")


@supervisor_router.message_created(F.message.body.text, MakeShift.shift_end)
async def enter_shift_end(event: MessageCreated, context: MemoryContext):
    await bot.send_action(event.message.sender.user_id)
    if await check_date_time_shift_format(event.message.body.text):
        data = await context.get_data()
        if await is_start_before_end(data.get('start'), event.message.body.text):
            await context.update_data(end=event.message.body.text)
            text = (
                f'Пожалуйста, проверьте все ли верно:\n\n'
                f'<b>Диспетчер</b>: {data.get("dispatch_name")}\n'
                f'<b>Тип смены</b>: {SHIFT_TYPES[int(data.get("shift"))]}\n'
                f'<b>Начало смены</b>: {data.get("start")}\n'
                f'<b>Конец смены</b>: {event.message.body.text}\n'
            )
            await event.message.answer(text, attachments=[shift_confirm()])
            await context.set_state(MakeShift.shift_correct)
        else:
            await event.message.answer("Дата начала смены не может быть больше даты конца смены.")
    else:
        await event.message.answer("Неверный формат даты, попробуйте еще раз.")


@supervisor_router.message_callback(F.callback.payload, MakeShift.shift_correct)
async def confirm_shift(event: MessageCallback, context: MemoryContext):
    data = await context.get_data()
    if event.callback.payload == 'correct':
        response = await make_shift_event(data)
        logger.info(f"confirm_shift response: {response}")
        # Временно показываем полный ответ для диагностики
        if response.get('success') == 1:
            await event.message.answer("Смена успешно выставлена!")
        else:
            await event.message.answer(
                f"АДС выдало ошибку:\n<code>{response}</code>"
            )
    elif event.callback.payload == 'incorrect':
        await event.message.answer("Создание смены отменено!")
    await bot.delete_message(message_id=event.message.body.mid)
    await context.clear()


# ─── ПРОСМОТР СМЕН ───────────────────────────────────────────────────────────

@supervisor_router.message_created(
    F.message.body.text == 'Посмотреть смены',
    IsSuperVisor()
)
async def view_shifts_start(event: MessageCreated, context: MemoryContext):
    await bot.send_action(event.message.sender.user_id)
    await event.message.answer('Напишите фамилию диспетчера 😊')
    await context.set_state(ViewShift.surname)


@supervisor_router.message_created(F.message.body.text, ViewShift.surname)
async def find_dispatcher_view(event: MessageCreated, context: MemoryContext):
    await bot.send_action(event.message.sender.user_id)
    dispatch_id, dispatch_name = await get_dispatch(event.message.body.text)
    if dispatch_id:
        await context.update_data(view_dispatch_id=dispatch_id, view_dispatch_name=dispatch_name)
        await event.message.answer(
            f'Нашла: <b>{dispatch_name}</b>\n\nЗа какое число показать смены?\nФормат: ДД.ММ.ГГГГ'
        )
        await context.set_state(ViewShift.date_select)
    else:
        await event.message.answer("Никого не нашла, попробуйте написать фамилию снова.")


def _parse_view_date(text: str):
    """Парсит DD.MM.YYYY → YYYY-MM-DD. Возвращает None если формат неверный."""
    text = text.strip()
    if not re.fullmatch(r'\d{2}\.\d{2}\.\d{4}', text):
        return None
    day, month, year = text.split('.')
    # базовая проверка
    d, m, y = int(day), int(month), int(year)
    if not (1 <= m <= 12 and 1 <= d <= 31 and y >= 2000):
        return None
    return f"{year}-{month}-{day}"


@supervisor_router.message_created(F.message.body.text, ViewShift.date_select)
async def view_shifts_by_date(event: MessageCreated, context: MemoryContext):
    await bot.send_action(event.message.sender.user_id)
    date_api = _parse_view_date(event.message.body.text)
    if not date_api:
        await event.message.answer("Неверный формат даты. Введите в формате ДД.ММ.ГГГГ, например 25.03.2025")
        return

    data = await context.get_data()
    dispatch_id = data.get("view_dispatch_id")
    dispatch_name = data.get("view_dispatch_name")

    shifts = await get_shifts_today(dispatch_id, date_api)

    if not shifts:
        await event.message.answer(
            f"Смен для <b>{dispatch_name}</b> на {event.message.body.text} не найдено.",
            attachments=[main_shifts()]
        )
        await context.clear()
        return

    lines = [f"📅 <b>Смены {dispatch_name} на {event.message.body.text}:</b>\n"]
    for s in shifts:
        type_id = s.get("_type_id") or s.get("type_id")
        type_name = SHIFT_TYPES.get(int(type_id), "Неизвестный тип") if type_id else "—"
        start = s.get("start") or "—"
        end = s.get("end") or "—"
        lines.append(f"• <b>{type_name}</b>\n  🕐 {start} → {end}")

    await event.message.answer(
        "\n\n".join(lines),
        attachments=[main_shifts()]
    )
    await context.clear()