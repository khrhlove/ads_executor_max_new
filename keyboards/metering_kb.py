from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types.attachments.buttons import CallbackButton, MessageButton


def main_metering_device_keyboard():
    builder = InlineKeyboardBuilder()
    builder.row(MessageButton(text="Передать показания"))
    builder.row(MessageButton(text="Главное меню"))
    return builder.as_markup()


def select_metering_device_keyboard(devices):
    builder = InlineKeyboardBuilder()
    for device in devices:
        builder.row(CallbackButton(
            text=device['MeteringDeviceNumber'],
            payload=f"metering_{device['id']}"
        ))
    return builder.as_markup()


def check_data():
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text="✅Все верно", payload='correct'))
    builder.row(CallbackButton(text="❌Заполнить сначала", payload='incorrect'))
    return builder.as_markup()
