from conf.connect import get_client
from create_bot import logger


resource_dict = {
    1: "\U00002744\U0001F4A7 Холодное водоснабжение",
    2: "\U00002668 Горячее водоснабжение",
    3: " \U000026A1 Электроэнергия",
    4: "\U0001F525 Газ",
    5: "\U0001F321 Тепловая энергия",
    6: "\U0001F6D7 Лифты",
}

emoji_resource = {
    1: "\U00002744\U0001F4A7",
    2: "\U00002668",
    3: "\U000026A1",
    4: "\U0001F525",
    5: "\U0001F321",
    6: "\U0001F6D7",
}


async def get_all_emergencies(user_id, org_id: int | None = None):
    client = await get_client()
    user_info = (await client.get(f"/v2/users?max_chat_id={user_id}")).json()
    if org_id is None:
        org_id = user_info["data"][0]["org_id"]
    emergencies_list = (
        await client.get(
            f"/v2/emergency?org_id[]={org_id}&status[]=0&expand=resource_id"
            "&resource_id[]=1&resource_id[]=2&resource_id[]=3&resource_id[]=4"
            "&resource_id[]=5&resource_id[]=6"
        )
    ).json()
    logger.info(f"Successfully fetched emergencies by user {user_id}")
    return emergencies_list["data"]


async def del_emergency(emergency_id):
    client = await get_client()
    await client.put(f"/v2/emergency/{emergency_id}", json={"status": 1})
    logger.info(f"Successfully deleted emergency {emergency_id}")


async def create_emergency(json_data, user_id, org_id: int | None = None):
    client = await get_client()
    user_info = (await client.get(f"/v2/users?max_chat_id={user_id}")).json()
    if org_id is None:
        org_id = user_info["data"][0]["org_id"]
    json_data["org_id"] = org_id
    result = (await client.post("/v2/emergency", json=json_data)).json()
    logger.info(f"Successfully created emergency {result}")
    return result
