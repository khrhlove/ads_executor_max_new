from conf.connect import get_client
from create_bot import logger


emoji_resource = {
    1: "\U00002744\U0001F4A7", 2: "\U00002668", 3: "\U000026A1",
    4: "\U0001F525", 5: "\U0001F321", 6: "\U0001F9EF", 7: "\U0001FAB5", 8: "\U0001F30A"
}


async def get_account_devices(user_id: int, account: str) -> dict:
    client = await get_client()
    user_info = (await client.get(f"/v2/users?max_chat_id={user_id}")).json()
    org_id = user_info["data"][0]["org_id"]
    account_info = (
        await client.get(
            f"/v2/metering-devices?org_id[]={org_id}&account={account}&expand=MunicipalResourceType"
        )
    ).json()
    return account_info["data"]


async def get_metering_device(device_id: int) -> dict:
    client = await get_client()
    device_info = (
        await client.get(f"/v2/metering-devices/{device_id}?expand=MunicipalResourceType")
    ).json()
    return device_info["data"]


async def send_metering_score(json_data: dict) -> dict:
    client = await get_client()
    resp = await client.post("/v2/metering-device-values", json=json_data)
    device_info = resp.json()
    logger.info(f"Successfully sent metering score {json_data.get('meteringDeviceId')}")
    return device_info
