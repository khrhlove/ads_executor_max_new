# ==== utils/houses.py ====
import re
from urllib.parse import quote_plus
from typing import Tuple, Dict, Optional

from conf.connect import get_client
from utils.auth import get_user_info

try:
    from simphile import compression_similarity
    _HAS_SIMPHILE = True
except ImportError:
    _HAS_SIMPHILE = False


# ──────────────────────────────────────────────────────────────────────────────
# Список аббревиатур-топонимов, которые нужно удалить из запроса
# ──────────────────────────────────────────────────────────────────────────────
_TOPO_ABBRS: list[str] = [
    "респ.", "край", "обл.", "г.ф.з.", "а.обл.", "а.окр.", "м.р-н", "г.о.",
    "г.п.", "с.п.", "вн.р-н", "вн.тер.г.", "пос.", "р-н", "с/с", "г.", "пгт.",
    "рп.", "кп.", "гп.", "п.", "аал", "арбан", "аул", "в-ки", "г-к", "з-ка",
    "п-к", "киш.", "п. ст.", "п. ж/д ст.", "ж/д бл-ст", "ж/д б-ка", "ж/д в-ка",
    "ж/д к-ма", "ж/д к-т", "ж/д пл-ма", "ж/д пл-ка", "ж/д п.п.", "ж/д о.п.",
    "ж/д рзд.", "ж/д ст.", "м-ко", "д.", "с.", "сл.", "ст.", "ст-ца", "у.", "х.",
    "рзд.", "зим.", "б-г", "вал", "ж/р", "зона", "кв-л", "мкр.", "ост-в", "парк",
    "платф.", "п/р", "р-н", "сад", "сквер", "тер.", "тер. СНО", "тер. ОНО",
    "тер. ДНО", "тер. СНТ", "тер. ОНТ", "тер. ДНТ", "тер. СПК", "тер. ОПК",
    "тер. ДПК", "тер. СНП", "тер. ОНП", "тер. ДНП", "тер. ТСН", "тер. ГСК",
    "ус.", "тер.ф.х.", "ю.", "ал.", "б-р", "взв.", "взд.", "дор.", "ззд.", "км",
    "к-цо", "коса", "лн.", "мгстр.", "наб.", "пер-д", "пер.", "пл-ка", "пл.",
    "пр-д", "пр-к", "пр-ка", "пр-лок", "пр-кт", "проул.", "рзд.", "ряд", "с-р",
    "с-к", "сзд.", "тракт", "туп.", "ул.", "ш.", "влд.", "г-ж", "д.", "двлд.",
    "зд.", "з/у", "кв.", "ком.", "подв.", "кот.", "п-б", "к.", "ОНС", "офис",
    "пав.", "помещ.", "раб.уч.", "скл.", "coop.", "стр.", "торг.зал", "цех",
]


# Сортируем по убыванию длины, чтобы длинные паттерны матчились первыми
_TOPO_ABBRS_SORTED = sorted(_TOPO_ABBRS, key=len, reverse=True)

# Регулярка для номера дома: «9А», «9 А», «9» в конце
_HOUSE_NUM_RE = re.compile(
    r'\b(\d+)\s*([а-яёА-ЯЁa-zA-Z])(?=\s|$)|'   # «9А» или «9 А»
    r'\b(\d+)(?=\s|$)',                            # просто «9»
    re.IGNORECASE
)


def _parse_query(query: str) -> Tuple[str, str]:
    """
    Разбирает пользовательский запрос на:
      - num_house : «9А», «9 А» или «9»
      - name_add  : остаток строки без аббревиатур и без номера дома

    Пример: «ул. чупряково д. 9а» → num_house='9А', name_add='чупряково'
    """
    text = query.strip()

    # 1. Ищем номер дома (берём последнее вхождение — обычно он в конце)
    num_house = ""
    last_match = None
    for m in _HOUSE_NUM_RE.finditer(text):
        last_match = m

    if last_match:
        if last_match.group(1) and last_match.group(2):
            # формат «9А» — нормализуем: число+буква слитно в верхнем регистре
            num_house = last_match.group(1) + last_match.group(2).upper()
        elif last_match.group(3):
            num_house = last_match.group(3)
        # удаляем совпадение из строки
        text = text[:last_match.start()] + text[last_match.end():]

    # 2. Убираем топонимические аббревиатуры (регистронезависимо)
    for abbr in _TOPO_ABBRS_SORTED:
        pattern = re.escape(abbr)
        text = re.sub(r'(?i)' + pattern, ' ', text)

    # 3. Убираем лишние знаки препинания и пробелы
    text = re.sub(r'[,;]+', ' ', text)
    name_add = re.sub(r'\s{2,}', ' ', text).strip()

    return num_house, name_add


def _alt_house_num(num_house: str) -> str:
    """
    Возвращает альтернативный формат номера дома:
      «9А» → «9 А»
      «9 А» → «9А»
      «9» → «9» (без изменений)
    """
    m_compact = re.match(r'^(\d+)([А-ЯЁA-Z])$', num_house, re.IGNORECASE)
    m_spaced = re.match(r'^(\d+)\s+([А-ЯЁA-Z])$', num_house, re.IGNORECASE)
    if m_compact:
        return m_compact.group(1) + ' ' + m_compact.group(2).upper()
    if m_spaced:
        return m_spaced.group(1) + m_spaced.group(2).upper()
    return num_house


async def _fetch_all_pages_by_address(user_id, address: str) -> Dict[str, int]:
    """
    Загружает все страницы домов по фильтру address= и возвращает
    словарь {адрес: id}.
    """
    user = await get_user_info(user_id)
    client = await get_client()
    result: Dict[str, int] = {}

    page = 1
    while True:
        url = (
            f"/v2/houses?status=1&org_id[]={user['org_id']}"
            f"&fields=id,address&per-page=100&page={page}"
            f"&address={quote_plus(address)}"
        )
        resp = await client.get(url)
        data = resp.json()

        # Пустой результат — выходим
        if data.get("success") == 1 and not data.get("data"):
            break

        for house in data.get("data", []):
            addr = house.get("address")
            hid = house.get("id")
            if addr and hid is not None:
                result[addr] = hid

        try:
            total_pages = int(resp.headers.get("X-Pagination-Page-Count", 1))
        except (TypeError, ValueError):
            total_pages = 1

        if page >= total_pages:
            break
        page += 1

    return result


def _score_address(address: str, num_house: str, name_add: str) -> float:
    """
    Оценивает степень совпадения адреса из API с искомым num_house и name_add.
    Возвращает float в [0, 1] — чем выше, тем лучше совпадение.
    """
    addr_lower = address.lower()
    num_lower = num_house.lower()
    name_lower = name_add.lower()

    score = 0.0

    # Совпадение по номеру дома (обязательный компонент)
    num_variants = {num_lower, _alt_house_num(num_house).lower()}
    num_found = any(v in addr_lower for v in num_variants)
    if not num_found:
        return 0.0  # без номера — не берём
    score += 0.5

    # Совпадение по name_add через simphile
    if name_lower and _HAS_SIMPHILE:
        try:
            sim = compression_similarity(name_lower, addr_lower)
            score += sim * 0.5
        except Exception:
            # Фоллбэк: простое вхождение подстроки
            if name_lower in addr_lower:
                score += 0.5
    elif name_lower:
        if name_lower in addr_lower:
            score += 0.5

    return score


async def find_house_by_name(name: str, addresses: Optional[Dict[str, int]] = None,
                              user_id=None) -> Dict[str, int]:
    """
    Улучшенный поиск дома по пользовательскому запросу.

    Алгоритм:
      1. Парсим запрос → num_house, name_add
      2. Запрашиваем API с address=num_house (все страницы)
      3. Если ничего — пробуем альтернативный формат (9А ↔ 9 А)
      4. Среди результатов отбираем лучшие по двойному критерию:
         num_house + name_add (через simphile)

    Если user_id не передан — старая логика по локальному словарю addresses.
    """
    if user_id is None:
        # ─── Обратная совместимость: поиск по переданному словарю ───────────
        if not addresses:
            return {}
        num_house, name_add = _parse_query(name)
        candidates = addresses
        # Фильтрация по num_house если найден
        if num_house:
            alts = {num_house.lower(), _alt_house_num(num_house).lower()}
            candidates = {
                addr: hid for addr, hid in addresses.items()
                if any(a in addr.lower() for a in alts)
            }
        if not candidates:
            candidates = addresses  # фоллбэк — ищем по всему словарю
        # Скоринг
        scored = [
            (_score_address(addr, num_house, name_add), addr, hid)
            for addr, hid in candidates.items()
        ]
        scored = [(s, a, h) for s, a, h in scored if s > 0]
        scored.sort(reverse=True)
        return {a: h for _, a, h in scored[:9]}

    # ─── Новая логика: поиск через API ──────────────────────────────────────
    num_house, name_add = _parse_query(name)

    if not num_house:
        # Нет номера дома — поиск по name_add напрямую
        candidates = await _fetch_all_pages_by_address(user_id, name_add or name)
        if not candidates:
            return {}
        # Отдаём топ-9 по simphile
        return _top_by_similarity(name_add or name, candidates)

    # Шаг 1: запрос по num_house
    candidates = await _fetch_all_pages_by_address(user_id, num_house)

    # Шаг 2: если пусто — пробуем альтернативный формат
    if not candidates:
        alt = _alt_house_num(num_house)
        if alt != num_house:
            candidates = await _fetch_all_pages_by_address(user_id, alt)

    if not candidates:
        return {}

    # Шаг 3: скоринг по num_house + name_add
    scored = [
        (_score_address(addr, num_house, name_add), addr, hid)
        for addr, hid in candidates.items()
    ]
    scored = [(s, a, h) for s, a, h in scored if s > 0]
    scored.sort(reverse=True)

    return {a: h for _, a, h in scored[:9]}


def _top_by_similarity(query: str, addresses: Dict[str, int], top_n: int = 9) -> Dict[str, int]:
    """Топ-N адресов по simphile или подстрочному совпадению."""
    q = query.lower()
    if _HAS_SIMPHILE:
        try:
            scored = [
                (compression_similarity(q, addr.lower()), addr, hid)
                for addr, hid in addresses.items()
            ]
            scored.sort(reverse=True)
            return {a: h for _, a, h in scored[:top_n] if _ > 0.2}
        except Exception:
            pass
    # Фоллбэк
    matches = {addr: hid for addr, hid in addresses.items() if q in addr.lower()}
    return dict(list(matches.items())[:top_n])


# ──────────────────────────────────────────────────────────────────────────────
# Остальные функции без изменений
# ──────────────────────────────────────────────────────────────────────────────
# utils/houses.py — добавить новую функцию

async def search_houses_smart(
    user_id, query: str, page: int = 1, org_id: int | None = None
) -> Tuple[Dict[str, int], int]:
    """
    Умный поиск для settings: парсит запрос → выбирает лучший search_term для API,
    делает запрос одной страницы, возвращает (houses_dict, total_pages).
    Пагинацию обеспечивает API — total_pages берётся из X-Pagination-Page-Count.
    """
    num_house, name_add = _parse_query(query)

    # Определяем лучший search_term для запроса к API
    if num_house:
        # Пробуем num_house — если первая страница пуста, пробуем альтернативный формат
        houses, total_pages = await get_houses_page(
            user_id, page=page, address=num_house, org_id=org_id
        )
        if not houses and page == 1:
            alt = _alt_house_num(num_house)
            if alt != num_house:
                houses, total_pages = await get_houses_page(
                    user_id, page=page, address=alt, org_id=org_id
                )
        return houses, total_pages

    # Нет номера — ищем по name_add или оригинальному запросу
    search_term = name_add if name_add else query
    return await get_houses_page(user_id, page=page, address=search_term, org_id=org_id)


async def get_houses_page(
    user_id,
    page: int = 1,
    per_page: int = 9,
    address: str | None = None,
    org_id: int | None = None,
) -> Tuple[Dict[str, int], int]:
    user = await get_user_info(user_id)
    client = await get_client()

    effective_org_id = org_id or user["org_id"]

    url = (
        f"/v2/houses?status=1&org_id[]={effective_org_id}"
        f"&fields=id,address&per-page={per_page}&page={page}"
    )
    if address:
        url += f"&address={quote_plus(address)}"

    resp = await client.get(url)
    try:
        pages = int(resp.headers.get("X-Pagination-Page-Count", 1))
    except (TypeError, ValueError):
        pages = 1

    houses_json = resp.json()
    houses_list: Dict[str, int] = {}
    for house in houses_json.get("data", []):
        addr = house.get("address")
        hid = house.get("id")
        if addr and hid is not None:
            houses_list[addr] = hid
    return houses_list, pages
    

async def get_houses(user_id, org_id: int | None = None) -> dict:
    result: Dict[str, int] = {}
    first_page, total_pages = await get_houses_page(
        user_id, page=1, per_page=100, org_id=org_id
    )
    result.update(first_page)
    for page in range(2, total_pages + 1):
        page_data, _ = await get_houses_page(
            user_id, page=page, per_page=100, org_id=org_id
        )
        result.update(page_data)
    return result


async def get_house_by_id(house_id) -> dict:
    client = await get_client()
    house_info = (await client.get(f"/v2/houses/{house_id}")).json()
    return house_info

async def get_houses_by_ids(house_ids: list) -> Dict[str, int]:
    """Загружает адреса для уже выбранных house_id."""
    result: Dict[str, int] = {}
    client = await get_client()
    for hid in house_ids:
        try:
            data = (await client.get(f"/v2/houses/{hid}")).json()
            addr = data.get("data", {}).get("address")
            if addr:
                result[addr] = int(hid)
        except Exception:
            pass
    return result


async def get_services(user_id, org_id: int | None = None) -> list:
    client = await get_client()
    user_info = (await client.get(f"/v2/users?max_chat_id={user_id}")).json()
    if org_id is None:
        org_id = user_info["data"][0]["org_id"]
    services = (
        await client.get(f"/v2/services?status=1&parentId[]=0&org_id[]={org_id}")
    ).json()
    return services["data"]

async def get_sectors(user_id, org_id: int | None = None) -> list:
    client = await get_client()
    user_info = (await client.get(f"/v2/users?max_chat_id={user_id}")).json()
    if org_id is None:
        org_id = user_info["data"][0]["org_id"]
    sectors = (await client.get(f"/v2/sectors?org_id[]={org_id}&status[]=1")).json()
    return sectors["data"]