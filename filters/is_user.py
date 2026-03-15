from maxapi.filters.filter import BaseFilter
from maxapi.types import MessageCreated, MessageCallback
from conf.connect import get_client
from typing import Union


class IsUser(BaseFilter):
    def __init__(self) -> None:
        ...

    async def __call__(self, event: Union[MessageCreated, MessageCallback]) -> bool:
        """
        Обычный пользователь — если в ЛЮБОЙ записи с этим max_chat_id роль performer.
        """
        if isinstance(event, MessageCreated):
            user_id = event.message.sender.user_id
        elif isinstance(event, MessageCallback):
            user_id = event.callback.user.user_id
        else:
            return False

        client = await get_client()
        find_user = (
            await client.get(
                f"/v2/users?max_chat_id={user_id}&expand=permissions,role"
            )
        ).json()
        data = find_user.get("data") or []
        if isinstance(data, dict):
            data = list(data.values())

        for item in data:
            role = item.get("role", {}) or {}
            if role.get("performer") == "Исполнитель":
                return True
        return False
