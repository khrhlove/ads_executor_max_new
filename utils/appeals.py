from conf.connect import get_client
from conf.configure import ads_statuses
from create_bot import logger
from typing import Optional


async def get_appeals_in_work(event, chosen_status, org_id: int | None = None) -> Optional[dict]:
    appeal_list = {"data": []}
    client = await get_client()
    find_user = (
        await client.get(
            f"/v2/users?max_chat_id={str(event.callback.user.user_id)}&expand=permissions"
        )
    ).json()
    try:
        user_id = find_user["data"][0]["id"]
    except Exception as e:
        logger.error(f"User {event.callback.user.user_id} not found: {e}")
        return "not_auth"
    if "AppealsShowOnlyMyRecords" in find_user["data"][0].get("permissions", []):
        all_appeals = (
            await client.get(
                f"/v2/appeals?expand=house&user_execute={user_id}&status[]={ads_statuses[chosen_status]}"
            )
        ).json()
    else:
        if org_id is None:
            org_id = find_user["data"][0]["org_id"]
        all_appeals = (
            await client.get(
                f"/v2/appeals?expand=house,user_execute&org_id[]={org_id}&status[]={ads_statuses[chosen_status]}"
            )
        ).json()
    for appeal in all_appeals["data"]:
        appeal_list["data"].append({
            "id": appeal["id"],
            "org_serial": appeal["org_serial"],
            "address": appeal["house"]["address"],
            "flat": appeal["room"] if appeal["room"] else "Не указано",
            "resident": appeal["resident_id"] if appeal["resident_id"] else "Не указано",
            "description": appeal["description"] if appeal["description"] else "Не указано",
            "emergency": appeal["emergency"],
            "phone": appeal["resident_phone"],
            "status": appeal["status"],
            "user_execute": (
                appeal["user_execute"]["fullName"] if appeal["user_execute"] else "Не указано"
            ),
        })
    if not all_appeals["data"]:
        return 0
    return appeal_list


async def get_appeal_status(appeal_id) -> int:
    client = await get_client()
    appeal_info = (await client.get(f"/v2/appeals/{appeal_id}")).json()
    return appeal_info["data"]["status"]


async def get_appeal_num(appeal_id) -> int:
    client = await get_client()
    appeal_info = (await client.get(f"/v2/appeals/{appeal_id}")).json()
    return appeal_info["data"]["org_serial"]


async def accept_appeal(appeal_id) -> int:
    client = await get_client()
    appeal_info = (await client.get(f"/v2/appeals/{appeal_id}")).json()
    if appeal_info["data"]["status"] == 1:
        send_data = await client.put(
            f"/v2/appeals/{appeal_id}",
            json={"status": 2},
        )
        return send_data.status_code
    return appeal_info["data"]["status"]


async def cancel_appeal(appeal_id) -> int:
    client = await get_client()
    appeal_info = (await client.get(f"/v2/appeals/{appeal_id}")).json()
    if appeal_info["data"]["status"] == 1:
        send_data = await client.put(
            f"/v2/appeals/{appeal_id}",
            json={"status": 4},
        )
        return send_data.status_code
    return appeal_info["data"]["status"]


async def complete_appeal(appeal_id):
    client = await get_client()
    appeal_info = (await client.get(f"/v2/appeals/{appeal_id}")).json()
    if appeal_info["data"]["status"] in [1, 2]:
        send_data = await client.put(
            f"/v2/appeals/{appeal_id}",
            json={"status": 3},
        )
        return send_data.status_code
    return appeal_info["data"]["status"]


async def save_appeal(json_data, photo=None):
    client = await get_client()
    finished_call = await client.post("/v2/appeals", json=json_data)
    if finished_call.status_code == 200:
        logger.info("Successfully saved appeal")
        finished_call = finished_call.json()
        num_appeal = finished_call["data"]["org_serial"]
        id_appeal = finished_call["data"]["id"]
        if photo:
            try:
                from pathlib import Path
                photo_path = Path(f"users_photo/{photo}.jpg")
                if photo_path.exists():
                    await client.post(
                        "/v2/files",
                        files=[("file", (f"{photo}.jpg", photo_path.read_bytes(), "image/jpeg"))],
                        data={"record_id": str(id_appeal), "record_table": "appeal"},
                    )
            except Exception as e:
                logger.error(f"Error uploading photo: {e}")
        return num_appeal


async def get_comment(appeal_id):
    client = await get_client()
    message = {}
    appeal_comments = (
        await client.get(f"/v2/comments?record_id={appeal_id}&table_id=1")
    ).json()
    if appeal_comments.get("data"):
        for appeal in appeal_comments["data"]:
            aid = appeal["id"]
            parent_id = appeal["parent_id"]
            text = appeal["text"]
            created_date = appeal["created_at"]
            user_id = appeal["user_id"]
            message[aid] = {
                "text": text,
                "parent": parent_id,
                "created_at": created_date,
                "user_id": user_id,
            }
    return message


async def send_comment(appeal_id, text, user_id):
    client = await get_client()
    mk_comment = await client.post(
        "/v2/comments",
        json={"text": text, "record_id": appeal_id, "table_id": 1, "user_id": user_id},
    )
    logger.info(f"Successfully send comment to {appeal_id}")
    return mk_comment.status_code


async def send_geolocation(user_id, latitude, longitude, appeal_id=None):
    client = await get_client()
    await client.post(
        "/v2/geolocations",
        json={
            "user_id": user_id,
            "latitude": latitude,
            "longtitude": longitude,
            "appeals": [appeal_id],
        },
    )


async def send_photo_to_appeal(appeal_id: int, photo_token: str):
    """
    Скачивает фото из MAX по токену и загружает в АДС как вложение к обращению.
    """
    from conf.connect import get_client, ext_client
    
    ads = await get_client()
    ext = await ext_client()
    
    try:
        # Шаг 1: скачиваем файл из MAX по токену
        download_url = f"https://api.max.ru/v1/uploads/{photo_token}"
        resp = await ext.get(download_url)
        if resp.status_code != 200:
            logger.error(f"Failed to download photo token={photo_token}, status={resp.status_code}")
            return
        
        photo_bytes = resp.content
        
        # Шаг 2: загружаем в АДС
        await ads.post(
            "/v2/files",
            files=[("file", (f"{photo_token}.jpg", photo_bytes, "image/jpeg"))],
            data={"record_id": str(appeal_id), "record_table": "appeal"},
        )
        logger.info(f"Photo uploaded to appeal {appeal_id}, token={photo_token}")
    except Exception as e:
        logger.error(f"Error uploading photo to appeal {appeal_id}: {e}")
