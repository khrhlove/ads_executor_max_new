from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types.attachments.buttons import CallbackButton, MessageButton


def main_emergency():
    builder = InlineKeyboardBuilder()
    builder.row(
        MessageButton(text="Активные аварии"),
        MessageButton(text="Создать аварию")
    )
    builder.row(MessageButton(text="Главное меню"))
    return builder.as_markup()


def emergency_edit(emergency_id):
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text="Ликвидировать аварию", payload=f'emergency_del_{emergency_id}'))
    return builder.as_markup()


def emergency_resource():
    builder = InlineKeyboardBuilder()
    resources = [
        ("Холодное водоснабжение", "resource_1"),
        ("Горячее водоснабжение", "resource_2"),
        ("Электроэнергия", "resource_3"),
        ("Газ", "resource_4"),
        ("Тепловая энергия", "resource_5"),
        ("Лифты", "resource_6"),
    ]
    for text, payload in resources:
        builder.row(CallbackButton(text=text, payload=payload))
    return builder.as_markup()


def select_house_keyboard(houses, predicted=None):
    builder = InlineKeyboardBuilder()
    for key, value in houses.items():
        builder.row(CallbackButton(text=key, payload=f'house_{value}'))
    if predicted != 'selected':
        builder.row(CallbackButton(text="Все дома", payload="house_all"))
    if predicted is True:
        builder.row(CallbackButton(text="Нет нужного", payload="not_found"))
    return builder.as_markup()


def select_all_houses_keyboard():
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text="Все дома", payload="house_all"))
    return builder.as_markup()


def check_data():
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text="✅Все верно", payload='correct'))
    builder.row(CallbackButton(text="❌Заполнить сначала", payload='incorrect'))
    return builder.as_markup()
