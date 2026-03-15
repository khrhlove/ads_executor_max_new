from conf.connect import get_client
from utils.auth import get_user_info


async def send_check_eds_appeal(user_id):
    client = await get_client()
    user_info = await get_user_info(user_id)
    # Если админ выбрал организацию в контексте — можно будет
    # переопределить org_id на основании этого значения.
    json_data = {
        "org_id": 51,
        "house_id": 21282,
        "room": "1",
        "resident_phone": user_info["phone"],
        "resident_id": user_info["fullName"],
        "description": "Запрос проверки",
        "registration_type": 5,
    }
    appeal = (await client.post("/v2/appeals", json=json_data)).json()
    return user_info["fullName"]


async def get_sip_statuses():
    from conf.configure import f2_token, api_f2_url
    import aiohttp

    msg = ""
    async with aiohttp.ClientSession(headers={"Authorization": f2_token}) as session:
        async with session.get(f"{api_f2_url}/sip/gateways/status") as response:
            json_data = await response.json()
    for key, value in json_data.items():
        msg += f"\n\nШлюз: {key}\nСтатус: {value}"
        if "Нет" not in value:
            msg += " \U00002714"
        else:
            msg += " \U0000274C"
    return msg


async def sip_restart(gw_name):
    from conf.configure import f2_token, api_f2_url
    import aiohttp

    async with aiohttp.ClientSession(headers={"Authorization": f2_token}) as session:
        async with session.get(f"{api_f2_url}/sip/gateways/{gw_name}/register") as response:
            if response.status == 200:
                json_data = await response.json()
            else:
                json_data = {"success": 0, "message": "Не нашла такого шлюза в БД!"}
    if json_data.get("success") == 1:
        return "Выполнено \U0001F6E0"
    return json_data.get("message", "Ошибка")
