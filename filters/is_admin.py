# filters/is_admin.py
from maxapi.filters import BaseFilter
from maxapi.types import MessageCreated, MessageCallback
from create_bot import admins


class IsAdmin(BaseFilter):
    def __init__(self):
        self.admin_ids = admins

    async def __call__(self, event) -> bool:
        # MessageCallback имеет event.user.user_id
        # MessageCreated имеет event.message.sender.user_id
        if isinstance(event, MessageCallback):
            user_id = event.callback.user.user_id
        elif isinstance(event, MessageCreated):
            user_id = event.message.sender.user_id
        else:
            return False

        return user_id in self.admin_ids