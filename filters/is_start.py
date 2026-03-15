# filters/is_start.py
from maxapi.filters.filter import BaseFilter
from maxapi.types import MessageCreated, UpdateUnion


class IsStartCommand(BaseFilter):
    """
    Срабатывает на /start (с любым deep-link аргументом) 
    или на текст 'Главное меню'.
    """

    _MENU_TEXT = "Главное меню"

    async def __call__(self, event: UpdateUnion) -> bool:
        if not isinstance(event, MessageCreated):
            return False

        text: str | None = event.message.body.text
        if not text:
            return False

        return text.strip() == self._MENU_TEXT or text.strip().startswith("/start")