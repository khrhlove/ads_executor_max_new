# middlewares/raw_middle_logger.py

import json
from typing import Callable, Any, Awaitable, Dict

from maxapi.filters.middleware import BaseMiddleware
from maxapi.context import MemoryContext

from logs.log_collector import get_logger
from filters.is_admin import IsAdmin
from filters.is_grand_user import IsGrandUser
from filters.is_supervisor import IsSuperVisor
from maxapi.dispatcher import UpdateType


logger = get_logger("raw_logs")


class LoggingMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[Any, Dict[str, Any]], Awaitable[Any]],
        event: Any,
        data: Dict[str, Any],
    ) -> Any:
        
        # Достаём first_name в зависимости от типа события
        try:
            if event.update_type == UpdateType.MESSAGE_CREATED:
                first_name = event.message.sender.first_name
            elif event.update_type == UpdateType.MESSAGE_CALLBACK:
                first_name = event.callback.user.first_name
            else:
                first_name = None
        except AttributeError:
            first_name = None

        # Логируем имя только если пользователь в нужной группе
        if first_name:
            if await IsAdmin()(event):
                logger.info(f"ВАЙТЛИСТ АДМИН: {first_name}")
            if await IsGrandUser()(event):
                logger.info(f"ГРАНДЮЗЕР: {first_name}")
            if await IsSuperVisor()(event):
                logger.info(f"СУПЕРАДМИН: {first_name}")

        logger.info(f"----- СОБЫТИЕ: {event.update_type} -----")

        context: MemoryContext | None = data.get("context")
        if context:
            try:
                state = await context.get_state()
                logger.info(f"FSM state: {state}")
            except Exception as e:
                logger.error(f"Ошибка получения state: {e}")
        else:
            logger.info("FSM state: None")

        try:
            logger.info(
                json.dumps(
                    event.model_dump(),
                    indent=2,
                    ensure_ascii=False,
                    default=str
                )
            )
        except Exception as e:
            logger.error(f"Не удалось сериализовать событие: {e}")

        logger.info("----------------------------------------------")
        return await handler(event, data)