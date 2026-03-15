from conf.connect import get_client
from keyboards.all_kb import notify_keyboard
from maxapi.enums.parse_mode import ParseMode
from create_bot import logger, bot


async def notify_switcher(event):
    client = await get_client()
    user = (await client.get(f"/v2/users?max_chat_id={event.callback.user.user_id}")).json()
    if user["data"][0]["notify_to_max"] == 0:
        await client.put(
            f"/v2/users/{user['data'][0]['id']}",
            json={"notify_to_max": 1},
        )
        await event.message.answer("Уведомления включены.\n\nСпасибо, я не подведу! \U0001F609")
        await event.message.delete()
    else:
        await client.put(
            f"/v2/users/{user['data'][0]['id']}",
            json={"notify_to_max": 0},
        )
        await event.message.answer(
            "Жаль, но я всегда буду рада Вам помочь, если передумаете, то можно включить"
            " уведомления нажав <b>Настроить уведомления</b>",
            parse_mode=ParseMode.HTML,
        )
        await event.message.delete()


async def notify_detection(event):
    client = await get_client()
    user = (await client.get(f"/v2/users?max_chat_id={event.message.sender.user_id}")).json()
    if user.get("data") and user["data"][0].get("notify_to_max") == 1:
        return 1
    return 0


async def notify_configure(event):
    status_notify = await notify_detection(event)
    logger.info(f"Notify settings {event.message.sender.user_id}")
    text = (
        "Уведомления в ЛС включены, хотите выключить?"
        if status_notify == 1
        else "Уведомления выключены, хотите включить?"
    )
    await event.message.answer(text, attachments=[notify_keyboard(status_notify)])
