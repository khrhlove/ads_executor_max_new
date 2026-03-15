from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types.attachments.buttons import CallbackButton


def guide_keyboard(page):
    builder = InlineKeyboardBuilder()
    if page + 1 == 16:
        builder.row(
            CallbackButton(text='Назад \U000025C0', payload=f'page_guide_{page - 1}'),
            CallbackButton(text='Закрыть', payload='close_guide')
        )
    elif page - 1 == -1:
        builder.row(
            CallbackButton(text='Далее \U000025B6', payload=f'page_guide_{page + 1}'),
            CallbackButton(text='Закрыть', payload='close_guide')
        )
    else:
        builder.row(
            CallbackButton(text='Назад \U000025C0', payload=f'page_guide_{page - 1}'),
            CallbackButton(text='Далее \U000025B6', payload=f'page_guide_{page + 1}')
        )
        builder.row(CallbackButton(text='Закрыть', payload='close_guide'))
    return builder.as_markup()
