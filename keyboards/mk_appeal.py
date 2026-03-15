from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types.attachments.buttons import CallbackButton


def select_house_keyboard(houses, predicted=None):
    builder = InlineKeyboardBuilder()
    for key, value in houses.items():
        builder.row(CallbackButton(text=key, payload=f'house_{value}'))
    if predicted:
        builder.row(CallbackButton(text="Нет нужного", payload="not_found"))
    return builder.as_markup()


def cancel_photo():
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text='Без фото', payload='photo_cancel'))
    return builder.as_markup()


def check_data():
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text="✅ Все верно", payload='correct'))
    builder.row(CallbackButton(text="❌ Заполнить сначала", payload='incorrect'))
    return builder.as_markup()
