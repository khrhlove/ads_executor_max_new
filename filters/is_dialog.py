# filters/is_dialog.py
from maxapi.filters import F, BaseFilter
from maxapi.types import UpdateUnion, MessageCreated, MessageCallback, BotStarted
from maxapi.enums.chat_type import ChatType


class FilterDialogChat(BaseFilter):
    """Пропускает только личные сообщения (диалоги)."""

    async def __call__(self, event: UpdateUnion) -> bool:
        if isinstance(event, MessageCreated):
            return bool(
                event.message and event.message.recipient
                and event.message.recipient.chat_type == ChatType.DIALOG
            )
        if isinstance(event, MessageCallback):
            return bool(
                event.message and event.message.recipient
                and event.message.recipient.chat_type == ChatType.DIALOG
            )
        if isinstance(event, BotStarted):
            return True
        return False
