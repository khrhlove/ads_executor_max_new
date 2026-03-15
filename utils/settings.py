from conf.connect import get_client
from typing import Optional


def _ids_to_objects(ids: list) -> list:
    """
    Преобразует входные значения в список числовых id для API.
    На вход может прийти список строк/чисел, например ["123", 456] → [123, 456].
    """
    result: list[int] = []
    for item in ids:
        try:
            result.append(int(item))
        except (ValueError, TypeError):
            continue
    return result


def _collect_param(params) -> list:
    """Извлекает id из ответа API и приводит к списку строковых идентификаторов.

    Поддерживаем варианты:
    - список объектов с ключом "id";
    - список примитивов (числа/строки);
    - одиночный объект/словарь;
    - одиночное примитивное значение (например, "AND").
    """
    if not params:
        return []

    # Если пришёл словарь
    if isinstance(params, dict):
        if "id" in params:
            return [str(params["id"])]
        result = []
        for value in params.values():
            if isinstance(value, dict) and "id" in value:
                result.append(str(value["id"]))
        return result

    # Если список/кортеж/множество
    if isinstance(params, (list, tuple, set)):
        result = []
        for item in params:
            if isinstance(item, dict) and "id" in item:
                result.append(str(item["id"]))
            else:
                result.append(str(item))
        return result

    # Одиночное значение (строка/число и т.п.)
    return [str(params)]


async def get_chat_params(chat_id) -> Optional[dict]:
    """Получает параметры чата из ADS API. Возвращает None, если запись не найдена."""
    client = await get_client()
    resp = await client.get(
        f"/v2/org-telegram?expand=sectors,houses,services,registration_types,condition_type&chat_id={chat_id}"
    )
    data = resp.json()
    if data.get("data"):
        chat_params = data["data"][0]
        decisions = ["is_emergency", "is_paid", "is_immediate", "is_guarantee", "is_empty_user"]
        ready_params = {}
        ready_params["sectors"] = _collect_param(chat_params.get("sectors"))
        ready_params["houses"] = _collect_param(chat_params.get("houses"))
        ready_params["services"] = _collect_param(chat_params.get("services"))
        ready_params["registration_types"] = _collect_param(chat_params.get("registration_types"))
        ready_params["condition_type"] = _collect_param(chat_params.get("condition_type"))
        for decision in decisions:
            ready_params[decision] = chat_params.get(decision, 0)
        return ready_params
    return None


async def set_chat_params(body: dict) -> None:
    """Сохраняет параметры чата в ADS API."""
    client = await get_client()
    resp = await client.get(
        f"/v2/org-telegram?expand=sectors,houses,services,registration_types&chat_id={str(body['chat_id'])}"
    )
    exist_params = resp.json()
    data = exist_params.get("data", [])
    if isinstance(data, dict):
        data = list(data.values())

    api_body = dict(body)
    api_body["sectors"] = _ids_to_objects(body.get("sectors", []))
    api_body["houses"] = _ids_to_objects(body.get("houses", []))
    api_body["services"] = _ids_to_objects(body.get("services", []))
    api_body["registration_types"] = _ids_to_objects(body.get("registration_types", []))
    # Всегда передаём условие объединения фильтров
    api_body["condition_type"] = "AND"

    if data:
        record_id = data[0]["id"]
        await client.put(f"/v2/org-telegram/{record_id}", json=api_body)
    else:
        await client.post(
            "/v2/org-telegram?expand=sectors,houses,services,registration_types,channel_type_id,condition_type",
            json=api_body,
        )
