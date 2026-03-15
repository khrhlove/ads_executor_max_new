from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types.attachments.buttons import CallbackButton
from maxapi.filters.callback_payload import CallbackPayload
import re
import unicodedata
from typing import Optional


PAGE_SIZE = 9


class SettingsPayload(CallbackPayload, prefix="settings"):
    chat_id: int
    action: str
    value: str = ""


def _p(chat_id: int, action: str, value: str = "") -> str:
    return SettingsPayload(chat_id=chat_id, action=action, value=value).pack()


def _normalize(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"\s+", " ", text)
    return text.strip().lower()


def _extract_tokens(text: str) -> list[str]:
    norm = _normalize(text)
    if not norm:
        return []
    tokens = re.split(r"[,\s]+", norm)
    return [t for t in tokens if len(t) > 1]


try:
    from simphile import compression_similarity

    _HAS_SIMPHILE = True
except ImportError:
    _HAS_SIMPHILE = False


def _find_by_similarity(query: str, addresses: dict[int, str]) -> dict[int, str]:
    norm_query = _normalize(query)
    query_tokens = _extract_tokens(query)

    substring_matches = {
        k for k, v in addresses.items() if norm_query and norm_query in _normalize(v)
    }
    if substring_matches:
        return {
            k: v
            for k, v in sorted(
                ((k, addresses[k]) for k in substring_matches), key=lambda kv: len(kv[1])
            )
        }

    if query_tokens:
        token_matches: dict[int, str] = {}
        for k, v in addresses.items():
            addr_tokens = _extract_tokens(v)
            addr_str = _normalize(v)
            if all(
                any(qt in at for at in addr_tokens) or qt in addr_str
                for qt in query_tokens
            ):
                token_matches[k] = v
        if token_matches:
            return dict(sorted(token_matches.items(), key=lambda kv: len(kv[1])))

    if _HAS_SIMPHILE:
        try:
            scored = [
                (compression_similarity(norm_query, _normalize(v)), k, v)
                for k, v in addresses.items()
            ]
            scored.sort(reverse=True)
            top = [(k, v) for score, k, v in scored if score > 0.3]
            if top:
                return {k: v for k, v in top}
        except Exception:
            pass

    return {}

def _format_button_text(text: str, max_len: int = 33) -> str:
    if len(text) <= max_len:
        return text
    return f"...{text[-30:]}"
    # return f"{text[:10]}...{text[-20:]}"


def main_kb(
    chat_id: int,
    checked=None,
    sectors_count: int | None = None,
    houses_count: int | None = None,
    services_count: int | None = None,
    regtypes_count: int | None = None,
):
    if checked is None:
        checked = {'is_emergency': 0, 'is_paid': 0, 'is_immediate': 0, 'is_guarantee': 0, 'is_empty_user': 0}

    def _with_count(label: str, count: int | None) -> str:
        return f"{label} ({count})" if count and count > 0 else label

    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(
        text=_with_count("Только по участкам", sectors_count) + " \U000027A1",
        payload=_p(chat_id, "open", "sectors")
    ))
    builder.row(CallbackButton(
        text=_with_count("Только по домам", houses_count) + " \U000027A1",
        payload=_p(chat_id, "open", "houses")
    ))
    builder.row(CallbackButton(
        text=_with_count("Только по услугам", services_count) + " \U000027A1",
        payload=_p(chat_id, "open", "services")
    ))
    builder.row(CallbackButton(
        text=_with_count("Только по типам регистрации", regtypes_count) + " \U000027A1",
        payload=_p(chat_id, "open", "regtype")
    ))
    builder.row(
        CallbackButton(
            text=f"{'✅ ' if checked['is_emergency'] else ''}Только аварийные",
            payload=_p(chat_id, "decision", "is_emergency")
        ),
        CallbackButton(
            text=f"{'✅ ' if checked['is_paid'] else ''}Только платные",
            payload=_p(chat_id, "decision", "is_paid")
        )
    )
    builder.row(
        CallbackButton(
            text=f"{'✅ ' if checked['is_immediate'] else ''}Только срочные",
            payload=_p(chat_id, "decision", "is_immediate")
        ),
        CallbackButton(
            text=f"{'✅ ' if checked['is_guarantee'] else ''}Только гарантийные",
            payload=_p(chat_id, "decision", "is_guarantee")
        )
    )
    builder.row(CallbackButton(
        text=f"{'✅ ' if checked['is_empty_user'] else ''}Без исполнителя",
        payload=_p(chat_id, "decision", "is_empty_user")
    ))
    builder.row(CallbackButton(text="🔄 Сбросить все фильтры", payload=_p(chat_id, "reset", "all")))
    builder.row(CallbackButton(text="🚀 Сохранить и запустить бота", payload=_p(chat_id, "save", "final")))
    return builder.as_markup()


def sectors_kb(chat_id: int, sectors, checked=None, page: int = 0, query: str | None = None):
    return sectors_kb_paged(chat_id, sectors, checked, page=page, query=query)


def sectors_kb_paged(chat_id: int, sectors, checked=None, page: int = 0, query: str | None = None):
    if checked is None:
        checked = []

    checked_set = set(str(i) for i in checked)

    # список (id, имя)
    items = [(int(s["id"]), s["name"]) for s in sectors]
    items.sort(key=lambda x: x[1])

    if query:
        addr_map = {i: name for i, name in items}
        filtered = _find_by_similarity(query, addr_map)
        items = list(filtered.items())

    # Выбранные — первыми
    items_selected = [(sid, name) for sid, name in items if str(sid) in checked_set]
    items_other = [(sid, name) for sid, name in items if str(sid) not in checked_set]
    items = items_selected + items_other

    total = len(items)
    builder = InlineKeyboardBuilder()

    if total == 0:
        builder.row(CallbackButton(text="Ничего не найдено", payload=_p(chat_id, "noop", "sectors")))
    elif total <= PAGE_SIZE:
        for sid, name in items:
            mark = "✅ " if str(sid) in checked_set else ""
            label = _format_button_text(name)
            builder.row(CallbackButton(text=f"{mark}{label}", payload=_p(chat_id, "sector", str(sid))))
    else:
        pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
        page = max(0, min(page, pages - 1))
        start = page * PAGE_SIZE
        end = min(start + PAGE_SIZE, total)
        for sid, name in items[start:end]:
            mark = "✅ " if str(sid) in checked_set else ""
            label = _format_button_text(name)
            builder.row(CallbackButton(text=f"{mark}{label}", payload=_p(chat_id, "sector", str(sid))))

        nav_buttons = [CallbackButton(text="🔍 Найти", payload=_p(chat_id, "search", "sectors"))]
        if page > 0:
            nav_buttons.append(CallbackButton(text="◀️ Пред.", payload=_p(chat_id, "page_sectors", str(page - 1))))
        if page < pages - 1:
            nav_buttons.append(CallbackButton(text="След. ▶️", payload=_p(chat_id, "page_sectors", str(page + 1))))
        builder.row(*nav_buttons)

    builder.row(CallbackButton(text="Сохранить 💾", payload=_p(chat_id, "save", "menu")))
    builder.row(CallbackButton(text="🧹Сбросить выбранное", payload=_p(chat_id, "reset", "sectors")))
    return builder.as_markup()


def houses_kb(chat_id: int, houses, checked=None, page: int = 1, total_pages: int = 1, is_search: bool = False):
    if checked is None:
        checked = []

    builder = InlineKeyboardBuilder()

    checked_set = set(str(hid) for hid in checked)
    selected_items = sorted(
        [(addr, hid) for addr, hid in houses.items() if str(hid) in checked_set],
        key=lambda kv: kv[0]
    )
    other_items = sorted(
        [(addr, hid) for addr, hid in houses.items() if str(hid) not in checked_set],
        key=lambda kv: kv[0]
    )

    for addr, hid in selected_items + other_items:
        mark = "✅ " if str(hid) in checked_set else ""
        label = _format_button_text(addr)
        builder.row(CallbackButton(text=f"{mark}{label}", payload=_p(chat_id, "house", str(hid))))

    # Навигационная строка: [🔍 Найти] [Пред.] [Вернуться↩️] [След.]
    if is_search:
        nav = [CallbackButton(text="🔍 Найти", payload=_p(chat_id, "search", "houses"))]
        if page > 1:
            nav.append(CallbackButton(text="◀️ Пред.", payload=_p(chat_id, "page_houses", str(page - 1))))
        nav.append(CallbackButton(text="Вернуться↩️", payload=_p(chat_id, "back", "houses_search")))
        if page < total_pages:
            nav.append(CallbackButton(text="След. ▶️", payload=_p(chat_id, "page_houses", str(page + 1))))
        builder.row(*nav)
    else:
        if total_pages > 1:
            nav = [CallbackButton(text="🔍 Найти", payload=_p(chat_id, "search", "houses"))]
            if page > 1:
                nav.append(CallbackButton(text="◀️ Пред.", payload=_p(chat_id, "page_houses", str(page - 1))))
            if page < total_pages:
                nav.append(CallbackButton(text="След. ▶️", payload=_p(chat_id, "page_houses", str(page + 1))))
            builder.row(*nav)

    builder.row(CallbackButton(text="Сохранить 💾", payload=_p(chat_id, "save", "menu")))
    builder.row(CallbackButton(text="🧹 Сбросить выбранное", payload=_p(chat_id, "reset", "houses")))
    return builder.as_markup()


def houses_search_empty_kb(chat_id: int):
    builder = InlineKeyboardBuilder()
    builder.row(
        CallbackButton(text="Вернуться↩️", payload=_p(chat_id, "back", "houses_search_empty"))
    )
    return builder.as_markup()

def houses_search_prompt_kb(chat_id: int):
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text="Вернуться↩️", payload=_p(chat_id, "back", "houses_search")))
    return builder.as_markup()


def sectors_search_prompt_kb(chat_id: int):
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text="Вернуться↩️", payload=_p(chat_id, "back", "sectors_search")))
    return builder.as_markup()


def services_search_prompt_kb(chat_id: int):
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text="Вернуться↩️", payload=_p(chat_id, "back", "services_search")))
    return builder.as_markup()


def services_kb(chat_id: int, services, checked=None, page: int = 0, query: str | None = None):
    return services_kb_paged(chat_id, services, checked, page=page, query=query)


def services_kb_paged(chat_id: int, services, checked=None, page: int = 0, query: str | None = None):
    if checked is None:
        checked = []

    checked_set = set(str(i) for i in checked)

    items = [(int(s["id"]), s["name"]) for s in services]
    items.sort(key=lambda x: x[1])

    if query:
        addr_map = {i: name for i, name in items}
        filtered = _find_by_similarity(query, addr_map)
        items = list(filtered.items())

    # Выбранные — первыми
    items_selected = [(sid, name) for sid, name in items if str(sid) in checked_set]
    items_other = [(sid, name) for sid, name in items if str(sid) not in checked_set]
    items = items_selected + items_other

    total = len(items)
    builder = InlineKeyboardBuilder()

    if total == 0:
        builder.row(CallbackButton(text="Ничего не найдено", payload=_p(chat_id, "noop", "services")))
    elif total <= PAGE_SIZE:
        for sid, name in items:
            mark = "✅ " if str(sid) in checked_set else ""
            label = _format_button_text(name)
            builder.row(CallbackButton(text=f"{mark}{label}", payload=_p(chat_id, "service", str(sid))))
    else:
        pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
        page = max(0, min(page, pages - 1))
        start = page * PAGE_SIZE
        end = min(start + PAGE_SIZE, total)
        for sid, name in items[start:end]:
            mark = "✅ " if str(sid) in checked_set else ""
            label = _format_button_text(name)
            builder.row(CallbackButton(text=f"{mark}{label}", payload=_p(chat_id, "service", str(sid))))

        nav_buttons = [CallbackButton(text="🔍 Найти", payload=_p(chat_id, "search", "services"))]
        if page > 0:
            nav_buttons.append(CallbackButton(text="◀️ Пред.", payload=_p(chat_id, "page_services", str(page - 1))))
        if page < pages - 1:
            nav_buttons.append(CallbackButton(text="След. ▶️", payload=_p(chat_id, "page_services", str(page + 1))))
        builder.row(*nav_buttons)

    builder.row(CallbackButton(text="Сохранить 💾", payload=_p(chat_id, "save", "menu")))
    builder.row(CallbackButton(text="🧹 Сбросить выбранное", payload=_p(chat_id, "reset", "services")))
    return builder.as_markup()


def regtype_kb(chat_id: int, checked=None):
    if checked is None:
        checked = []
    reg_types = {
        1: 'По телефону', 2: 'Через приложение', 3: 'Через сайт',
        4: 'По электронной почте', 5: 'По почте', 6: 'Лично',
        7: 'Внутренняя', 8: 'Контролирующие органы', 9: 'Голосовой помощник'
    }
    builder = InlineKeyboardBuilder()
    for key, value in reg_types.items():
        mark = '✅ ' if str(key) in checked else ''
        builder.row(CallbackButton(text=f"{mark}{value}", payload=_p(chat_id, "regtype", str(key))))
    builder.row(CallbackButton(text='Сохранить 💾', payload=_p(chat_id, "save", "menu")))
    builder.row(CallbackButton(text='🧹 Сбросить выбранное', payload=_p(chat_id, "reset", "regtype")))
    return builder.as_markup()


def orgs_select_kb(chat_id: int, orgs: list[dict]):
    """
    orgs: список {"org_id": int, "short_name": str, "role_name": str}
    """
    builder = InlineKeyboardBuilder()
    for o in orgs:
        try:
            org_id = int(o.get("org_id") or 0)
        except (TypeError, ValueError):
            org_id = 0
        if not org_id:
            continue
        short_name = o.get("short_name") or f"Организация {org_id}"
        role_name = o.get("role_name") or ""
        label = short_name if not role_name else f"{short_name} ({role_name})"
        builder.row(
            CallbackButton(text=label, payload=_p(chat_id, "choose_org", str(org_id)))
        )
    builder.row(CallbackButton(text="Отмена", payload=_p(chat_id, "cancel", "org")))
    return builder.as_markup()
