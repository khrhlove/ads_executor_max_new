# filters/is_grand_user.py
from maxapi.filters.filter import BaseFilter
from maxapi.types import MessageCreated, MessageCallback, BotAdded
from typing import Union
from conf.connect import get_client


class IsGrandUser(BaseFilter):
    def __init__(self) -> None:
        ...

    async def __call__(self, event: Union[MessageCreated, MessageCallback, BotAdded]) -> bool:
        """
        Пользователь считается «грандом», если в ЛЮБОЙ записи АДС с его max_chat_id
        есть permission 'OrgTelegram'.
        """
        try:
            if isinstance(event, BotAdded):
                user_id = event.user.user_id
            elif isinstance(event, MessageCallback):
                user_id = event.callback.user.user_id
            elif isinstance(event, MessageCreated):
                user_id = event.message.sender.user_id
            else:
                return False

            client = await get_client()
            find_user = (
                await client.get(f"/v2/users?max_chat_id={user_id}&expand=permissions")
            ).json()

            data = find_user.get("data") or []
            if isinstance(data, dict):
                data = list(data.values())

            for item in data:
                perms = item.get("permissions", []) or []
                if "OrgTelegram" in perms:
                    return True
            return False

        except Exception:
            return False
