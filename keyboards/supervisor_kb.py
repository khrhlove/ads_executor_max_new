from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types.attachments.buttons import CallbackButton, MessageButton


def main_supervisor():
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text="Смены", payload="sv_shifts_menu"))
    return builder.as_markup()


def main_shifts():
    builder = InlineKeyboardBuilder()
    builder.row(MessageButton(text="Создать смену"))
    builder.row(MessageButton(text="Посмотреть смены"))
    return builder.as_markup()


def dispatch_selector(dispatcher_id, dispatcher_name):
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text=dispatcher_name, payload=f"dispatch_{dispatcher_id}"))
    builder.row(CallbackButton(text='Выбрать другого', payload="dispatch_cancel"))
    return builder.as_markup()


def shift_type():
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text="Дневная смена", payload="shift_9"))
    builder.row(CallbackButton(text="Ночная смена", payload="shift_10"))
    builder.row(CallbackButton(text="Дополнительная смена", payload="shift_11"))
    return builder.as_markup()


def shift_confirm():
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text="✅ Все верно", payload='correct'))
    builder.row(CallbackButton(text="❌ Заполнить сначала", payload='incorrect'))
    return builder.as_markup()