from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types.attachments.buttons import (
    CallbackButton,
    RequestContactButton,
    MessageButton,
    LinkButton,
    RequestGeoLocationButton,
)
from conf.configure import site_url


def format_button_text(text: str, max_len: int = 41) -> str:
    if len(text) <= max_len:
        return text

    start = text[:19]
    end = text[-19:]
    return f"{start}...{end}"


def start_keyboard():
    builder = InlineKeyboardBuilder()
    builder.row(RequestContactButton(text="Поделиться контактом\U0001F4DE"))
    return builder.as_markup()


def main_menu():
    builder = InlineKeyboardBuilder()
    builder.row(
        MessageButton(text="Мои обращения"),
        MessageButton(text="Создать обращение"),
    )
    builder.row(
        MessageButton(text="Аварии"),
        CallbackButton(text="🆘ТехПоддержка", payload="techsup"),
    )
    # builder.row(
    #     MessageButton(text="⚡ Быстрые действия"),
    # )
    return builder.as_markup()


def orgs_select_keyboard(orgs: list[dict]):
    """
    Клавиатура выбора организации.

    Ожидается список словарей:
      {"org_id": int, "short_name": str}
    """
    builder = InlineKeyboardBuilder()
    for org in orgs:
        org_id = org.get("org_id")
        short_name = org.get("short_name") or f"Организация {org_id}"
        text = format_button_text(short_name)
        builder.row(
            CallbackButton(
                text=text,
                payload=f"choose_org_{org_id}",
            )
        )
    return builder.as_markup()

def go_to_ls():
    builder = InlineKeyboardBuilder()
    builder.row(
        LinkButton(
            text="Перейти в личные сообщения",
            url="https://max.ru/id5507240880_2_bot",
        )
    )
    return builder.as_markup()


def info_kb(appeal, appeal_id, user_name, msg_id, chat_msg):
    builder = InlineKeyboardBuilder()
    builder.row(
        LinkButton(text=f"Обращение {appeal}", url=f'{site_url}/appeals/{appeal_id}'),
        CallbackButton(text=f"\U0001F3CE {user_name} - Прибыл на место", payload='just_info')
    )
    return builder.as_markup()


def apply_with_geo():
    builder = InlineKeyboardBuilder()
    builder.row(RequestGeoLocationButton(text="Подтвердить"))
    return builder.as_markup()


def return_menu():
    builder = InlineKeyboardBuilder()
    builder.row(MessageButton(text="Главное меню"))
    return builder.as_markup()


def notify_keyboard(status_notify):
    builder = InlineKeyboardBuilder()
    builder.row(
        CallbackButton(
            text='Включить \U0001F514' if status_notify == 0 else 'Выключить \U0001F515',
            payload='notify_on'
        ),
        CallbackButton(text='Отказаться', payload=f'notify_off_{status_notify}')
    )
    return builder.as_markup()


def appeal_keyboard_menu():
    builder = InlineKeyboardBuilder()
    builder.row(
        CallbackButton(text='Новые \U0001F195', payload='status_new'),
        CallbackButton(text='В работе \U0001F6E0', payload='status_inwork')
    )
    builder.row(
        CallbackButton(text='Выполненные \U00002714', payload='status_finished'),
        CallbackButton(text='Отмененные \U0000274C', payload='status_canceled')
    )
    return builder.as_markup()


def appeal_keyboard_action(appeal, appeal_status=None, send_geo=False):
    builder = InlineKeyboardBuilder()
    if appeal_status in [1, 2]:
        if send_geo:
            builder.row(CallbackButton(text='На месте', payload=f'spotted_{appeal}'))
        builder.row(CallbackButton(text='Выполнено', payload=f'complete_{appeal}'))
    builder.row(LinkButton(text='Подробнее', url=f'{site_url}/appeals/{appeal}'))
    return builder.as_markup()


def appeals_keyboard(appeal, chosen_status):
    builder = InlineKeyboardBuilder()
    if chosen_status == 'new':
        builder.row(
            CallbackButton(text='Принять', payload=f"accept_{appeal['id']}"),
            CallbackButton(text='Отменить', payload=f"cancel_{appeal['id']}")
        )
        builder.row(
            LinkButton(text='Открыть на сайте', url=f"{site_url}/appeals/{appeal['id']}"),
            CallbackButton(text='Комментарии', payload=f"comment_{appeal['id']}")
        )
    elif chosen_status == 'inwork':
        builder.row(
            CallbackButton(text='Отметить, как "Завершено"', payload=f"complete_{appeal['id']}")
        )
        builder.row(
            LinkButton(text='Открыть на сайте', url=f"{site_url}/appeals/{appeal['id']}"),
            CallbackButton(text='Комментарии', payload=f"comment_{appeal['id']}")
        )
    else:
        builder.row(
            LinkButton(text='Открыть на сайте', url=f"{site_url}/appeals/{appeal['id']}"),
            CallbackButton(text='Комментарии', payload=f"comment_{appeal['id']}")
        )
    return builder.as_markup()


def comment_add_kb(call):
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text='Написать комментарий', payload=f"add_comment_{call}"))
    return builder.as_markup()


def cancel_photo():
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text='Отменить', payload="photo_to_cancel"))
    return builder.as_markup()
