from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types.attachments.buttons import MessageButton


def main_admin():
    builder = InlineKeyboardBuilder()
    builder.row(
        MessageButton(text="Проверить ЕДС"),
        MessageButton(text="SIP регистрации"),
    )
    return builder.as_markup()
