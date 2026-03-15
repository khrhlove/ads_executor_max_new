from conf.connect import get_client
from logs.log_collector import get_logger

logger = get_logger("supervisors")

ORG_ID = 21
SHIFT_TYPE_IDS = [9, 10, 11]
SHIFT_TYPES = {9: 'Дневная смена', 10: 'Ночная смена', 11: 'Дополнительная смена'}


async def get_dispatch(surname: str):
    client = await get_client()
    try:
        resp = await client.get(
            f"/v2/users?surname={surname}&org_id[]={ORG_ID}&role[]=supermanager"
        )
        data = resp.json()
        if data.get("data"):
            user = data["data"][0]
            return user["id"], user["fullName"]
    except Exception as e:
        logger.error(f"get_dispatch error: {e}")
    return None, None


async def make_shift_event(data: dict) -> dict:
    client = await get_client()
    try:
        payload = {
            "user_id": data.get("dispatch_id"),
            "org_id": ORG_ID,
            "type_id": int(data.get("shift")),
            "date": data.get("date"),
            "start": data.get("start"),
            "end": data.get("end"),
        }
        logger.info(f"make_shift_event payload: {payload}")
        resp = await client.post("/v2/events", json=payload)
        result = resp.json()
        logger.info(f"make_shift_event response status={resp.status_code} body={result}")
        return result
    except Exception as e:
        logger.error(f"make_shift_event error: {e}")
        return {"success": 0}


async def get_shifts_today(user_id: int, date_str: str) -> list[dict]:
    """
    Делает отдельный GET-запрос для каждого type_id (9, 10, 11).
    date_str передаётся в формате YYYY-MM-DD (уже сконвертированный).
    Возвращает список найденных смен со всех трёх запросов.
    """
    client = await get_client()
    results = []
    for type_id in SHIFT_TYPE_IDS:
        try:
            resp = await client.get(
                f"/v2/events?user_id[]={user_id}&org_id={ORG_ID}&type_id[]={type_id}&start={date_str}"
            )
            if resp.status_code == 200:
                data = resp.json()
                shifts = data.get("data", [])
                if isinstance(shifts, list):
                    for s in shifts:
                        s["_type_id"] = type_id  # добавляем для отображения
                    results.extend(shifts)
                elif isinstance(shifts, dict):
                    for s in shifts.values():
                        s["_type_id"] = type_id
                        results.append(s)
            else:
                logger.warning(f"get_shifts_today type_id={type_id} status={resp.status_code}")
        except Exception as e:
            logger.error(f"get_shifts_today type_id={type_id} error: {e}")
    return results