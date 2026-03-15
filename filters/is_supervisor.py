from maxapi.filters.filter import BaseFilter
from maxapi.types import MessageCreated, MessageCallback
from conf.connect import get_client


class IsSuperVisor(BaseFilter):
    def __init__(self) -> None:
        ...

    async def __call__(self, event) -> bool:
        # Получаем user_id в зависимости от типа события
        if isinstance(event, MessageCallback):
            user_id = event.callback.user.user_id
        elif isinstance(event, MessageCreated):
            user_id = event.message.sender.user_id
        else:
            return False

        client = await get_client()
        try:
            find_user = (
                await client.get(
                    f"/v2/users?max_chat_id={user_id}&expand=permissions,role"
                )
            ).json()
            if find_user.get("data"):
                role = find_user["data"][0].get("role", {})
                if role.get("superadmin") is not None:
                    return True
        except Exception:
            pass
        return False