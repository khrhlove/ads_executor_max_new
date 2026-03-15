# ==== handlers/settings.py ====
from create_bot import bot
from maxapi import Router, F
from maxapi.types import MessageCreated, MessageCallback, BotAdded
from maxapi.context import MemoryContext, StatesGroup, State
from filters.is_grand_user import IsGrandUser
from filters.is_group import FilterGroupChat
from keyboards.settings_kb import (
    main_kb,
    sectors_kb,
    houses_kb,
    houses_search_empty_kb,
    houses_search_prompt_kb,
    sectors_search_prompt_kb,
    services_search_prompt_kb,
    services_kb,
    regtype_kb,
    SettingsPayload,
    orgs_select_kb,
)
from utils.auth import get_user_info
from utils.auth import get_ads_users_by_max_chat_id
from utils.houses import (
    get_sectors,
    get_houses_page,
    get_services,
    search_houses_smart,
    get_houses_by_ids,
)
from utils.settings import (
    get_chat_params,
    set_chat_params,
)
from logs.log_collector import get_logger
from maxapi.enums.parse_mode import ParseMode

class SetSettings(StatesGroup):
    group_settings_start = State()
    decision_filter = State()
    sectors_filter = State()
    houses_filter = State()
    services_filter = State()
    regtype_filter = State()

settings_router = Router()

logger = get_logger("settings")

# =========================================================
# Универсальная загрузка настроек из API в контекст
# =========================================================
async def _ensure_context_loaded(user_id: int, context: MemoryContext) -> bool:
    """
    Legacy: для старых сообщений с payload без chat_id.
    Теперь восстановление без chat_id невозможно, поэтому просто проверяем,
    что контекст уже инициализирован.
    """
    data = await context.get_data()
    return bool(data.get("_loaded") and data.get("group_settings_start"))


async def _ensure_context_loaded_by_chat(
    user_id: int, chat_id: int, context: MemoryContext
) -> None:
    """
    Инициализирует/обновляет контекст настроек для конкретного group chat.
    Работает без каких-либо файлов — chat_id приходит из callback payload.
    """
    data = await context.get_data()
    if data.get("_loaded") and int(data.get("group_settings_start") or 0) == int(chat_id):
        return
    await _load_saved_into_context(user_id, chat_id, context)

async def _load_saved_into_context(user_id: int, chat_id: int, context: MemoryContext):
    org_params = await get_chat_params(chat_id=chat_id)
    decisions = {
        'is_emergency': 0,
        'is_paid': 0,
        'is_immediate': 0,
        'is_guarantee': 0,
        'is_empty_user': 0
    }
    sectors = []
    houses = []
    services = []
    regtypes = []
    if org_params:
        decisions = {k: org_params.get(k, 0) for k in decisions.keys()}
        sectors = org_params.get('sectors', [])
        houses = org_params.get('houses', [])
        services = org_params.get('services', [])
        regtypes = org_params.get('registration_types', [])
    await context.set_state(SetSettings.group_settings_start)
    await context.update_data(
        group_settings_start=chat_id,
        decision_filter=decisions,
        sectors_filter=sectors,
        houses_filter=houses,
        services_filter=services,
        regtype_filter=regtypes,
        _loaded=True
    )
    return decisions


async def _get_saved_params(chat_id: int) -> tuple[dict, list, list, list, list]:
    org_params = await get_chat_params(chat_id=chat_id)
    decisions = {
        'is_emergency': 0,
        'is_paid': 0,
        'is_immediate': 0,
        'is_guarantee': 0,
        'is_empty_user': 0
    }
    sectors: list = []
    houses: list = []
    services: list = []
    regtypes: list = []
    if org_params:
        decisions = {k: org_params.get(k, 0) for k in decisions.keys()}
        sectors = org_params.get('sectors', []) or []
        houses = org_params.get('houses', []) or []
        services = org_params.get('services', []) or []
        regtypes = org_params.get('registration_types', []) or []
    return decisions, sectors, houses, services, regtypes

def _houses_text(houses_filter: list) -> str:
    count = len(houses_filter)
    if count:
        return f"Выберите дома из списка:\n<i>Выбрано: {count}</i>"
    return "Выберите дома из списка:"

# =========================================================
# При добавлении бота в чат
# =========================================================
@settings_router.bot_added()
async def start_group_chat(event: BotAdded, context: MemoryContext):
    chat_id = event.chat_id
    user_id = event.user.user_id if event.user else None
    logger.info(f"Bot added to chat {chat_id}, by user {user_id}")
    # await bot.send_message(
    #     chat_id=chat_id,
    #     text=(
    #         "Всем привет! 👋\n\n"
    #         # "Я ваш помощник по работе с АДС. 🚒\n\n"
    #         # "Для настройки администратор должен написать мне лично "
    #         # "команду /start"
    #     )
    # )
    if not user_id:
        return
    # Если у пользователя несколько организаций — сначала просим выбрать,
    # иначе дальнейшие списки домов/участков/услуг будут неоднозначны.
    org_id = await _ensure_org_selected_for_settings(user_id, chat_id, context)
    if org_id is None:
        return
    decisions, sectors, houses, services, regtypes = await _get_saved_params(chat_id)
    await bot.send_message(
        user_id=user_id,
        text=(
            'Вы добавили меня в групповой чат.\n\n'
            'Выберите настройки уведомлений или нажмите '
            '"Сохранить и запустить бота".'
        ),
        attachments=[main_kb(
            chat_id=chat_id,
            checked=decisions,
            sectors_count=len(sectors),
            houses_count=len(houses),
            services_count=len(services),
            regtypes_count=len(regtypes),
        )]
    )

# =========================================================
# Команда /settings
# =========================================================
@settings_router.message_created(F.message.body.text == '/settings', IsGrandUser(), FilterGroupChat())
async def call_settings(event: MessageCreated, context: MemoryContext):
    group_chat_id = event.message.recipient.chat_id
    user_id = event.message.sender.user_id
    logger.info(f"Calling settings: {user_id}")
    org_id = await _ensure_org_selected_for_settings(user_id, group_chat_id, context)
    if org_id is None:
        return
    decisions, sectors, houses, services, regtypes = await _get_saved_params(group_chat_id)
    await bot.send_message(
        user_id=user_id,
        text=(
            'Настройки уведомлений для группового чата.\n\n'
            'Измените параметры и нажмите "Сохранить и запустить бота".'
        ),
        attachments=[main_kb(
            chat_id=group_chat_id,
            checked=decisions,
            sectors_count=len(sectors),
            houses_count=len(houses),
            services_count=len(services),
            regtypes_count=len(regtypes),
        )]
    )

@settings_router.message_created(F.message.body.text == '/settings')
async def call_settings_no_perm(event: MessageCreated):
    await event.message.answer(
        "У вас недостаточно прав для изменения настроек уведомлений."
    )


def _build_orgs_info(users: list[dict]) -> list[dict]:
    """
    Приводит список записей АДС к виду:
      {"org_id": ..., "short_name": ..., "role_name": ...}
    """
    orgs: list[dict] = []
    for u in users:
        org_id = u.get("org_id")
        orgs_list = u.get("orgs") or []
        short_name = ""
        if isinstance(orgs_list, list) and orgs_list:
            short_name = orgs_list[0].get("ShortName", "") or ""
        role_dict = u.get("role") or {}
        role_name = next(iter(role_dict.values()), "")
        orgs.append(
            {
                "org_id": org_id,
                "short_name": short_name,
                "role_name": role_name,
            }
        )
    return orgs


async def _ensure_org_selected_for_settings(
    user_id: int, chat_id: int, context: MemoryContext
) -> int | None:
    """
    Возвращает org_id для дальнейших запросов (дома/участки/услуги).
    Если у пользователя несколько организаций и выбор не сделан — просит выбрать.
    """
    data = await context.get_data()
    chosen = data.get("choosen_org_id")
    if chosen:
        try:
            return int(chosen)
        except (TypeError, ValueError):
            pass

    ads_users = await get_ads_users_by_max_chat_id(user_id)
    orgs = _build_orgs_info(ads_users)
    # Убираем дубли по org_id
    uniq: dict[int, dict] = {}
    for o in orgs:
        try:
            oid = int(o.get("org_id") or 0)
        except (TypeError, ValueError):
            continue
        if oid and oid not in uniq:
            uniq[oid] = o
    orgs = list(uniq.values())

    if not orgs:
        return None
    if len(orgs) == 1:
        oid = int(orgs[0]["org_id"])
        await context.update_data(choosen_org_id=oid)
        return oid

    await bot.send_message(
        user_id=user_id,
        text="Нашёл несколько ваших организаций. Выберите, для какой организации настраиваем фильтры.",
        attachments=[orgs_select_kb(chat_id, orgs)],
    )
    return None


@settings_router.message_callback(SettingsPayload.filter())
async def settings_callbacks_v2(
    event: MessageCallback, context: MemoryContext, payload: SettingsPayload
):
    """
    Новая ветка настроек: chat_id всегда приходит в payload, поэтому
    last_settings_chat.json больше не нужен.
    """
    user_id = event.callback.user.user_id
    try:
        group_chat_id = int(payload.chat_id)
    except (TypeError, ValueError):
        await event.answer(notification="Не удалось определить чат настроек.", notify=False)
        return

    # Тихо подтверждаем callback, чтобы не крутился спиннер
    try:
        await event.answer(notify=False)
    except Exception:
        pass

    if payload.action == "cancel":
        await bot.delete_message(message_id=event.message.body.mid)
        return

    # Выбор организации
    if payload.action == "choose_org":
        try:
            org_id = int(payload.value)
        except (TypeError, ValueError):
            await bot.send_message(user_id=user_id, text="Не удалось определить организацию, попробуйте ещё раз.")
            return
        await context.update_data(choosen_org_id=org_id)
        await bot.delete_message(message_id=event.message.body.mid)
        decisions, sectors, houses, services, regtypes = await _get_saved_params(group_chat_id)
        await bot.send_message(
            user_id=user_id,
            text="Организация выбрана. Продолжайте настройку уведомлений.",
            attachments=[
                main_kb(
                    chat_id=group_chat_id,
                    checked=decisions,
                    sectors_count=len(sectors),
                    houses_count=len(houses),
                    services_count=len(services),
                    regtypes_count=len(regtypes),
                )
            ],
        )
        return

    # Для любых остальных действий — гарантируем контекст по group_chat_id
    await _ensure_context_loaded_by_chat(user_id, group_chat_id, context)
    data = await context.get_data()

    # org_id нужен для запросов домов/участков/услуг
    needs_org = payload.action in {
        "open",
        "sector",
        "service",
        "house",
        "regtype",
        "search",
        "page_sectors",
        "page_services",
        "page_houses",
    }
    org_id: int | None = None
    if needs_org:
        org_id = await _ensure_org_selected_for_settings(user_id, group_chat_id, context)
        if org_id is None:
            return

    # ─── Главные действия ────────────────────────────────────────────────
    if payload.action == "decision":
        decision_filter = data.get("decision_filter") or {
            "is_emergency": 0,
            "is_paid": 0,
            "is_immediate": 0,
            "is_guarantee": 0,
            "is_empty_user": 0,
        }
        decision = payload.value
        if decision in decision_filter:
            decision_filter[decision] = 0 if decision_filter.get(decision) else 1
        await context.update_data(decision_filter=decision_filter)
        data = await context.get_data()
        sectors = data.get('sectors_filter', []) or []
        houses = data.get('houses_filter', []) or []
        services = data.get('services_filter', []) or []
        regtypes = data.get('regtype_filter', []) or []
        await bot.edit_message(
            message_id=event.message.body.mid,
            text=event.message.body.text,
            attachments=[main_kb(
                chat_id=group_chat_id,
                checked=decision_filter,
                sectors_count=len(sectors),
                houses_count=len(houses),
                services_count=len(services),
                regtypes_count=len(regtypes),
            )]
        )
        return

    if payload.action == "open":
        if payload.value == "sectors":
            sectors_filters = data.get("sectors_filter", [])
            sectors = await get_sectors(user_id, org_id=org_id)
            await context.set_state(SetSettings.sectors_filter)
            await context.update_data(sectors_page=0, sectors_search_query=None, sectors_search_wait=False)
            count = len(sectors_filters)
            text = f"Выберите участки из списка:\n<i>Выбрано: {count}</i>" if count else "Выберите участки из списка:"
            await bot.edit_message(
                message_id=event.message.body.mid,
                text=text,
                attachments=[sectors_kb(group_chat_id, sectors, sectors_filters)],
                parse_mode=ParseMode.HTML
            )
            return

        if payload.value == "houses":
            houses_filter = data.get("houses_filter", [])
            houses, total_pages = await get_houses_page(user_id, page=1, org_id=org_id)
            if houses_filter:
                selected_houses = await get_houses_by_ids(houses_filter)
                houses.update(selected_houses)
            await context.set_state(SetSettings.houses_filter)
            await context.update_data(
                houses_page=1,
                houses_pages_total=total_pages,
                houses_search_query=None,
                houses_search_wait=False,
            )
            await bot.edit_message(
                message_id=event.message.body.mid,
                text=_houses_text(houses_filter),
                attachments=[houses_kb(group_chat_id, houses, houses_filter, page=1, total_pages=total_pages, is_search=False)]
            )
            return

        if payload.value == "services":
            services_filters = data.get("services_filter", [])
            services = await get_services(user_id, org_id=org_id)
            await context.set_state(SetSettings.services_filter)
            await context.update_data(services_page=0, services_search_query=None, services_search_wait=False)
            count = len(services_filters)
            text = f"Выберите услуги из списка:\n<i>Выбрано: {count}</i>" if count else "Выберите услуги из списка:"
            await bot.edit_message(
                message_id=event.message.body.mid,
                text=text,
                attachments=[services_kb(group_chat_id, services, services_filters)],
                parse_mode=ParseMode.HTML
            )
            return

        if payload.value == "regtype":
            regtype_filters = data.get("regtype_filter", [])
            await context.set_state(SetSettings.regtype_filter)
            await bot.edit_message(
                message_id=event.message.body.mid,
                text=event.message.body.text,
                attachments=[regtype_kb(group_chat_id, regtype_filters)]
            )
            return

    if payload.action == "sector":
        sector_id = payload.value
        sectors_filter = data.get("sectors_filter", [])
        page = data.get("sectors_page", 0)
        query = data.get("sectors_search_query")
        if sector_id in sectors_filter:
            sectors_filter.remove(sector_id)
        else:
            sectors_filter.append(sector_id)
        await context.update_data(sectors_filter=sectors_filter)
        sectors = await get_sectors(user_id, org_id=org_id)
        count = len(sectors_filter)
        text = f"Выберите участки из списка:\n<i>Выбрано: {count}</i>" if count else "Выберите участки из списка:"
        await bot.edit_message(
            message_id=event.message.body.mid,
            text=text,
            attachments=[sectors_kb(group_chat_id, sectors, sectors_filter, page=page, query=query)],
            parse_mode=ParseMode.HTML
        )
        return

    if payload.action == "page_sectors":
        sectors_filter = data.get("sectors_filter", [])
        query = data.get("sectors_search_query")
        try:
            page = int(payload.value)
        except (TypeError, ValueError):
            page = 0
        await context.update_data(sectors_page=page)
        sectors = await get_sectors(user_id, org_id=org_id)
        await bot.edit_message(
            message_id=event.message.body.mid,
            text=event.message.body.text,
            attachments=[sectors_kb(group_chat_id, sectors, sectors_filter, page=page, query=query)]
        )
        return

    if payload.action == "house":
        house_id = payload.value
        houses_filter = data.get("houses_filter", [])
        page = data.get("houses_page", 1)
        total_pages = data.get("houses_pages_total", 1)
        query = data.get("houses_search_query")
        if house_id in houses_filter:
            houses_filter.remove(house_id)
        else:
            houses_filter.append(house_id)
        await context.update_data(houses_filter=houses_filter)
        if query:
            houses, total_pages = await search_houses_smart(user_id, query, page=page, org_id=org_id)
            is_search = True
        else:
            houses, total_pages = await get_houses_page(user_id, page=page, org_id=org_id)
            is_search = False
        await bot.edit_message(
            message_id=event.message.body.mid,
            text=_houses_text(houses_filter),
            attachments=[houses_kb(group_chat_id, houses, houses_filter, page=page, total_pages=total_pages, is_search=is_search)]
        )
        return

    if payload.action == "page_houses":
        houses_filter = data.get("houses_filter", [])
        query = data.get("houses_search_query")
        try:
            page = int(payload.value)
        except (TypeError, ValueError):
            page = 1
        if page < 1:
            page = 1
        if query:
            houses, total_pages = await search_houses_smart(user_id, query, page=page, org_id=org_id)
            is_search = True
        else:
            houses, total_pages = await get_houses_page(user_id, page=page, org_id=org_id)
            is_search = False
        await context.update_data(houses_page=page, houses_pages_total=total_pages)
        await bot.edit_message(
            message_id=event.message.body.mid,
            text=_houses_text(houses_filter),
            attachments=[houses_kb(group_chat_id, houses, houses_filter, page=page, total_pages=total_pages, is_search=is_search)]
        )
        return

    if payload.action == "service":
        service_id = payload.value
        services_filter = data.get("services_filter", [])
        page = data.get("services_page", 0)
        query = data.get("services_search_query")
        if service_id in services_filter:
            services_filter.remove(service_id)
        else:
            services_filter.append(service_id)
        await context.update_data(services_filter=services_filter)
        services = await get_services(user_id, org_id=org_id)
        count = len(services_filter)
        text = f"Выберите услуги из списка:\n<i>Выбрано: {count}</i>" if count else "Выберите услуги из списка:"
        await bot.edit_message(
            message_id=event.message.body.mid,
            text=text,
            attachments=[services_kb(group_chat_id, services, services_filter, page=page, query=query)],
            parse_mode=ParseMode.HTML
        )
        return

    if payload.action == "page_services":
        services_filter = data.get("services_filter", [])
        query = data.get("services_search_query")
        try:
            page = int(payload.value)
        except (TypeError, ValueError):
            page = 0
        await context.update_data(services_page=page)
        services = await get_services(user_id, org_id=org_id)
        await bot.edit_message(
            message_id=event.message.body.mid,
            text=event.message.body.text,
            attachments=[services_kb(group_chat_id, services, services_filter, page=page, query=query)]
        )
        return

    if payload.action == "regtype":
        regtype_id = payload.value
        regtype_filter = data.get("regtype_filter", [])
        if regtype_id in regtype_filter:
            regtype_filter.remove(regtype_id)
        else:
            regtype_filter.append(regtype_id)
        await context.update_data(regtype_filter=regtype_filter)
        await bot.edit_message(
            message_id=event.message.body.mid,
            text=event.message.body.text,
            attachments=[regtype_kb(group_chat_id, regtype_filter)]
        )
        return

    if payload.action == "search":
        if payload.value == "sectors":
            await context.update_data(sectors_search_wait=True)
            await bot.send_message(
                user_id=user_id,
                text="Введите часть названия участка для поиска.",
                attachments=[sectors_search_prompt_kb(group_chat_id)]
            )
            return
        if payload.value == "houses":
            await context.update_data(
                houses_search_wait=True,
                houses_prev_page=data.get("houses_page", 1),
                houses_prev_pages_total=data.get("houses_pages_total", 1),
                houses_prev_query=data.get("houses_search_query"),
            )
            await bot.send_message(
                user_id=user_id,
                text="Введите часть адреса дома для поиска.",
                attachments=[houses_search_prompt_kb(group_chat_id)]
            )
            return
        if payload.value == "services":
            await context.update_data(services_search_wait=True)
            await bot.send_message(
                user_id=user_id,
                text="Введите часть названия услуги для поиска.",
                attachments=[services_search_prompt_kb(group_chat_id)]
            )
            return

    if payload.action == "back":
        if payload.value == "sectors_search":
            sectors_filter = data.get("sectors_filter", [])
            await context.update_data(sectors_search_wait=False, sectors_search_query=None, sectors_page=0)
            sectors = await get_sectors(user_id, org_id=org_id)
            await bot.delete_message(message_id=event.message.body.mid)
            await bot.send_message(
                user_id=user_id,
                text=f"Выберите участки из списка:\n<i>Выбрано: {len(sectors_filter)}</i>" if sectors_filter else "Выберите участки из списка:",
                attachments=[sectors_kb(group_chat_id, sectors, sectors_filter, page=0)],
                parse_mode=ParseMode.HTML,
            )
            return

        if payload.value in {"houses_search", "houses_search_empty"}:
            houses_filter = data.get("houses_filter", [])
            prev_page = data.get("houses_prev_page", 1)
            houses, total_pages = await get_houses_page(user_id, page=prev_page, org_id=org_id)
            await context.update_data(
                houses_search_wait=False,
                houses_search_query=None,
                houses_page=prev_page,
                houses_pages_total=total_pages,
            )
            await bot.delete_message(message_id=event.message.body.mid)
            if payload.value == "houses_search_empty":
                await bot.send_message(
                    user_id=user_id,
                    text=_houses_text(houses_filter),
                    attachments=[houses_kb(group_chat_id, houses, houses_filter, page=prev_page, total_pages=total_pages, is_search=False)],
                )
            return

        if payload.value == "services_search":
            services_filter = data.get("services_filter", [])
            await context.update_data(services_search_wait=False, services_search_query=None, services_page=0)
            services = await get_services(user_id, org_id=org_id)
            await bot.delete_message(message_id=event.message.body.mid)
            await bot.send_message(
                user_id=user_id,
                text=f"Выберите услуги из списка:\n<i>Выбрано: {len(services_filter)}</i>" if services_filter else "Выберите услуги из списка:",
                attachments=[services_kb(group_chat_id, services, services_filter, page=0)],
                parse_mode=ParseMode.HTML,
            )
            return

    if payload.action == "reset":
        type_setting = (payload.value or "") + "_filter"
        if type_setting == "sectors_filter":
            await context.update_data(sectors_filter=[])
        elif type_setting == "houses_filter":
            await context.update_data(houses_filter=[])
        elif type_setting == "services_filter":
            await context.update_data(services_filter=[])
        elif type_setting == "regtype_filter":
            await context.update_data(regtype_filter=[])
        elif type_setting == "all_filter":
            decision_filter = {
                "is_emergency": 0, "is_paid": 0, "is_immediate": 0,
                "is_guarantee": 0, "is_empty_user": 0,
            }
            await context.set_state(SetSettings.group_settings_start)
            await context.update_data(
                group_settings_start=group_chat_id,
                decision_filter=decision_filter,
                sectors_filter=[],
                houses_filter=[],
                services_filter=[],
                regtype_filter=[],
                _loaded=True,
            )
        data = await context.get_data()
        decision_filter = data.get("decision_filter") or {
            "is_emergency": 0, "is_paid": 0, "is_immediate": 0, "is_guarantee": 0, "is_empty_user": 0
        }
        sectors = data.get('sectors_filter', []) or []
        houses = data.get('houses_filter', []) or []
        services = data.get('services_filter', []) or []
        regtypes = data.get('regtype_filter', []) or []
        await context.set_state(SetSettings.group_settings_start)
        await bot.edit_message(
            message_id=event.message.body.mid,
            text=event.message.body.text,
            attachments=[main_kb(
                chat_id=group_chat_id,
                checked=decision_filter,
                sectors_count=len(sectors),
                houses_count=len(houses),
                services_count=len(services),
                regtypes_count=len(regtypes),
            )],
        )
        return

    if payload.action == "save" and payload.value == "menu":
        data = await context.get_data()
        decision_filter = data.get("decision_filter") or {
            "is_emergency": 0, "is_paid": 0, "is_immediate": 0, "is_guarantee": 0, "is_empty_user": 0
        }
        sectors = data.get('sectors_filter', []) or []
        houses = data.get('houses_filter', []) or []
        services = data.get('services_filter', []) or []
        regtypes = data.get('regtype_filter', []) or []
        await bot.edit_message(
            message_id=event.message.body.mid,
            text="Настройки уведомлений для группового чата. Измените параметры и нажмите \"Сохранить и запустить бота\".",
            attachments=[main_kb(
                chat_id=group_chat_id,
                checked=decision_filter,
                sectors_count=len(sectors),
                houses_count=len(houses),
                services_count=len(services),
                regtypes_count=len(regtypes),
            )],
        )
        await context.set_state(SetSettings.group_settings_start)
        return

    if payload.action == "save" and payload.value == "final":
        # Финальное сохранение в API
        data = await context.get_data()
        group_chat_id = data.get("group_settings_start") or group_chat_id
        if not group_chat_id:
            await bot.send_message(
                user_id=user_id,
                text='⚠️ Сессия настройки устарела. Пожалуйста, отправьте /settings в групповом чате заново.',
            )
            return
        # org_id берём из выбора компании
        effective_org_id = (await context.get_data()).get("choosen_org_id") or org_id
        if not effective_org_id:
            org_data = await get_user_info(user_id)
            effective_org_id = org_data.get("org_id")
        sectors = data.get('sectors_filter') or []
        houses = data.get('houses_filter') or []
        services = data.get('services_filter') or []
        regtypes = data.get('regtype_filter') or []
        decisions = data.get('decision_filter') or {
            'is_emergency': 0,
            'is_paid': 0,
            'is_immediate': 0,
            'is_guarantee': 0,
            'is_empty_user': 0
        }
        json_data = {
            "org_id": int(effective_org_id),
            "chat_id": str(group_chat_id),
            'sectors': sectors,
            'houses': houses,
            'services': services,
            'registration_types': regtypes,
            'channel_type_id': 2,
            **decisions,
        }
        await set_chat_params(json_data)
        await bot.send_message(
            user_id=user_id,
            text=(
                "Настройки успешно применены. Если вы хотите перенастроить фильтрацию — "
                "отправьте /settings в чате группы."
            ),
        )
        await bot.send_message(
            chat_id=group_chat_id,
            text="Меня настроили. \U0001F973\n\nУже слежу за заявками."
        )
        return


# =========================================================
# Переключение фильтров решений
# =========================================================
@settings_router.message_callback(F.callback.payload.startswith('is_'))
async def set_filter_only(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    decision_filter = data.get("decision_filter") or {
        "is_emergency": 0, "is_paid": 0, "is_immediate": 0, "is_guarantee": 0, "is_empty_user": 0
    }
    decision = event.callback.payload
    decision_filter[decision] = 0 if decision_filter.get(decision) else 1
    await context.update_data(decision_filter=decision_filter)
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    sectors = data.get('sectors_filter', []) or []
    houses = data.get('houses_filter', []) or []
    services = data.get('services_filter', []) or []
    regtypes = data.get('regtype_filter', []) or []
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=event.message.body.text,
        attachments=[main_kb(
            chat_id=int(group_chat_id),
            checked=decision_filter,
            sectors_count=len(sectors),
            houses_count=len(houses),
            services_count=len(services),
            regtypes_count=len(regtypes),
        )]
    )

# =========================================================
# Секторы
# =========================================================
@settings_router.message_callback(F.callback.payload == 'by_sectors')
async def set_sectors_filter(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    sectors_filters = data.get("sectors_filter", [])
    org_id = data.get("choosen_org_id")
    sectors = await get_sectors(user_id, org_id=org_id)
    await context.set_state(SetSettings.sectors_filter)
    await context.update_data(sectors_page=0, sectors_search_query=None, sectors_search_wait=False)
    count = len(sectors_filters)
    text = f"Выберите участки из списка:\n<i>Выбрано: {count}</i>" if count else "Выберите участки из списка:"
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=text,
        attachments=[sectors_kb(int(group_chat_id), sectors, sectors_filters)],
        parse_mode=ParseMode.HTML
    )

@settings_router.message_callback(
    F.callback.payload.startswith("sector_"),
    SetSettings.sectors_filter
)
async def set_sectors_filter_edit(event: MessageCallback, context: MemoryContext):
    sector_id = event.callback.payload.split('_')[1]
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=event.callback.user.user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    sectors_filter = data.get("sectors_filter", [])
    page = data.get("sectors_page", 0)
    query = data.get("sectors_search_query")
    if sector_id in sectors_filter:
        sectors_filter.remove(sector_id)
    else:
        sectors_filter.append(sector_id)
    await context.update_data(sectors_filter=sectors_filter)
    org_id = data.get("choosen_org_id")
    sectors = await get_sectors(event.callback.user.user_id, org_id=org_id)
    count = len(sectors_filter)
    text = f"Выберите участки из списка:\n<i>Выбрано: {count}</i>" if count else "Выберите участки из списка:"
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=text,
        attachments=[sectors_kb(int(group_chat_id), sectors, sectors_filter, page=page, query=query)],
        parse_mode=ParseMode.HTML
    )

@settings_router.message_callback(
    F.callback.payload == "sectors_search",
    SetSettings.sectors_filter
)
async def sectors_search_start(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    await context.update_data(sectors_search_wait=True)
    await bot.send_message(
        user_id=user_id,
        text="Введите часть названия участка для поиска.",
        attachments=[sectors_search_prompt_kb(int(group_chat_id))]
    )

@settings_router.message_callback(
    F.callback.payload.startswith("sectors_page_"),
    SetSettings.sectors_filter
)
async def sectors_change_page(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    sectors_filter = data.get("sectors_filter", [])
    query = data.get("sectors_search_query")
    try:
        page = int(event.callback.payload.split("_")[-1])
    except ValueError:
        page = 0
    await context.update_data(sectors_page=page)
    org_id = data.get("choosen_org_id")
    sectors = await get_sectors(user_id, org_id=org_id)
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=event.message.body.text,
        attachments=[sectors_kb(int(group_chat_id), sectors, sectors_filter, page=page, query=query)]
    )

@settings_router.message_created(SetSettings.sectors_filter)
async def sectors_search_input(event: MessageCreated, context: MemoryContext):
    user_id = event.message.sender.user_id
    data = await context.get_data()
    if not data.get("sectors_search_wait"):
        return
    query = (event.message.body.text or "").strip()
    sectors_filter = data.get("sectors_filter", [])
    await context.update_data(
        sectors_search_query=query,
        sectors_search_wait=False,
        sectors_page=0,
    )
    group_chat_id = data.get("group_settings_start")
    org_id = data.get("choosen_org_id")
    sectors = await get_sectors(user_id, org_id=org_id)
    await bot.send_message(
        user_id=user_id,
        text="Результаты поиска по участкам:",
        attachments=[sectors_kb(int(group_chat_id), sectors, sectors_filter, page=0, query=query)] if group_chat_id else [],
    )

@settings_router.message_callback(
    F.callback.payload == "sectors_search_back",
    SetSettings.sectors_filter
)
async def sectors_search_back(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    sectors_filter = data.get("sectors_filter", [])
    await context.update_data(sectors_search_wait=False, sectors_search_query=None, sectors_page=0)
    org_id = data.get("choosen_org_id")
    sectors = await get_sectors(user_id, org_id=org_id)
    await bot.delete_message(message_id=event.message.body.mid)
    # count = len(sectors_filter)
    # text = f"Выберите участки из списка:\n<i>Выбрано: {count}</i>" if count else "Выберите участки из списка:"
    # await bot.send_message(
    #     user_id=user_id,
    #     text=text,
    #     attachments=[sectors_kb(sectors, sectors_filter, page=0)],
    #     parse_mode=ParseMode.HTML
    # )

# =========================================================
# Дома
# =========================================================
@settings_router.message_callback(F.callback.payload == 'by_houses')
async def set_houses_filter(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    houses_filter = data.get("houses_filter", [])
    # Первая страница из API
    org_id = data.get("choosen_org_id")
    houses, total_pages = await get_houses_page(user_id, page=1, org_id=org_id)
    # Подгружаем уже выбранные и мержим — они окажутся первыми через checked_set в houses_kb
    if houses_filter:
        selected_houses = await get_houses_by_ids(houses_filter)
        houses.update(selected_houses)
    await context.set_state(SetSettings.houses_filter)
    await context.update_data(
        houses_page=1,
        houses_pages_total=total_pages,
        houses_search_query=None,
        houses_search_wait=False,
    )
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=_houses_text(houses_filter),
        attachments=[houses_kb(int(group_chat_id), houses, houses_filter, page=1, total_pages=total_pages, is_search=False)]
    )

@settings_router.message_callback(
    F.callback.payload.startswith('house_'),
    SetSettings.houses_filter
)
async def set_houses_filter_edit(event: MessageCallback, context: MemoryContext):
    house_id = event.callback.payload.split('_')[1]
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=event.callback.user.user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    houses_filter = data.get("houses_filter", [])
    page = data.get("houses_page", 1)
    total_pages = data.get("houses_pages_total", 1)
    query = data.get("houses_search_query")
    user_id = event.callback.user.user_id
    org_id = data.get("choosen_org_id")
    if house_id in houses_filter:
        houses_filter.remove(house_id)
    else:
        houses_filter.append(house_id)
    await context.update_data(houses_filter=houses_filter)
    if query:
        houses, total_pages = await search_houses_smart(user_id, query, page=page, org_id=org_id)
        is_search = True
    else:
        houses, total_pages = await get_houses_page(user_id, page=page, org_id=org_id)
        is_search = False
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=_houses_text(houses_filter),
        attachments=[houses_kb(int(group_chat_id), houses, houses_filter, page=page, total_pages=total_pages, is_search=is_search)]
    )

@settings_router.message_callback(
    F.callback.payload == "houses_search",
    SetSettings.houses_filter
)
async def houses_search_start(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    await context.update_data(
        houses_search_wait=True,
        houses_prev_page=data.get("houses_page", 1),
        houses_prev_pages_total=data.get("houses_pages_total", 1),
        houses_prev_query=data.get("houses_search_query"),
    )
    await bot.send_message(
        user_id=user_id,
        text="Введите часть адреса дома для поиска.",
        attachments=[houses_search_prompt_kb(int(group_chat_id))]
    )

@settings_router.message_callback(
    F.callback.payload.startswith("houses_page_"),
    SetSettings.houses_filter
)
async def houses_change_page(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    houses_filter = data.get("houses_filter", [])
    query = data.get("houses_search_query")
    org_id = data.get("choosen_org_id")
    try:
        page = int(event.callback.payload.split("_")[-1])
    except ValueError:
        page = 1
    if page < 1:
        page = 1
    if query:
        houses, total_pages = await search_houses_smart(user_id, query, page=page, org_id=org_id)
        is_search = True
    else:
        houses, total_pages = await get_houses_page(user_id, page=page, org_id=org_id)
        is_search = False
    await context.update_data(houses_page=page, houses_pages_total=total_pages)
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=_houses_text(houses_filter),
        attachments=[houses_kb(int(group_chat_id), houses, houses_filter, page=page, total_pages=total_pages, is_search=is_search)]
    )

@settings_router.message_created(SetSettings.houses_filter)
async def houses_search_input(event: MessageCreated, context: MemoryContext):
    user_id = event.message.sender.user_id
    data = await context.get_data()
    if not data.get("houses_search_wait"):
        return
    query = (event.message.body.text or "").strip()
    houses_filter = data.get("houses_filter", [])
    group_chat_id = data.get("group_settings_start")
    org_id = data.get("choosen_org_id")
    houses, total_pages = await search_houses_smart(user_id, query, page=1, org_id=org_id)
    if not houses:
        await bot.send_message(
            user_id=user_id,
            text="❌ Ничего не найдено. Введите другой запрос",
            attachments=[houses_search_empty_kb(int(group_chat_id))] if group_chat_id else [],
        )
        return
    await context.update_data(
        houses_search_query=query,
        houses_search_wait=False,
        houses_page=1,
        houses_pages_total=total_pages,
    )
    await bot.send_message(
        user_id=user_id,
        text=_houses_text(houses_filter),
        attachments=[houses_kb(int(group_chat_id), houses, houses_filter, page=1, total_pages=total_pages, is_search=True)] if group_chat_id else [],
    )

@settings_router.message_callback(
    F.callback.payload == "houses_search_back",
    SetSettings.houses_filter
)
async def houses_search_back(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    houses_filter = data.get("houses_filter", [])
    prev_page = data.get("houses_prev_page", 1)
    prev_pages_total = data.get("houses_prev_pages_total", 1)
    # Возвращаемся к обычной пагинации без поискового запроса
    org_id = data.get("choosen_org_id")
    houses, total_pages = await get_houses_page(user_id, page=prev_page, org_id=org_id)
    await context.update_data(
        houses_search_wait=False,
        houses_search_query=None,   # ← сбрасываем поисковый запрос
        houses_page=prev_page,
        houses_pages_total=total_pages,
    )
    await bot.delete_message(message_id=event.message.body.mid)
    # await bot.send_message(
    #     user_id=user_id,
    #     text=_houses_text(houses_filter),
    #     attachments=[houses_kb(houses, houses_filter, page=prev_page, total_pages=total_pages, is_search=False)],
    # )

@settings_router.message_callback(
    F.callback.payload == "houses_search_empty",
    SetSettings.houses_filter
)
async def houses_search_empty(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    houses_filter = data.get("houses_filter", [])
    prev_page = data.get("houses_prev_page", 1)
    prev_pages_total = data.get("houses_prev_pages_total", 1)
    # Возвращаемся к обычной пагинации без поискового запроса
    org_id = data.get("choosen_org_id")
    houses, total_pages = await get_houses_page(user_id, page=prev_page, org_id=org_id)
    await context.update_data(
        houses_search_wait=False,
        houses_search_query=None,   # ← сбрасываем поисковый запрос
        houses_page=prev_page,
        houses_pages_total=total_pages,
    )
    await bot.delete_message(message_id=event.message.body.mid)
    await bot.send_message(
        user_id=user_id,
        text=_houses_text(houses_filter),
        attachments=[houses_kb(int(group_chat_id), houses, houses_filter, page=prev_page, total_pages=total_pages, is_search=False)],
    )

# =========================================================
# Услуги
# =========================================================
@settings_router.message_callback(F.callback.payload == 'by_services')
async def set_services_filter(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    services_filters = data.get("services_filter", [])
    org_id = data.get("choosen_org_id")
    services = await get_services(user_id, org_id=org_id)
    await context.set_state(SetSettings.services_filter)
    await context.update_data(services_page=0, services_search_query=None, services_search_wait=False)
    count = len(services_filters)
    text = f"Выберите услуги из списка:\n<i>Выбрано: {count}</i>" if count else "Выберите услуги из списка:"
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=text,
        attachments=[services_kb(int(group_chat_id), services, services_filters)],
        parse_mode=ParseMode.HTML
    )

@settings_router.message_callback(
    F.callback.payload.startswith('service_'),
    SetSettings.services_filter
)
async def set_services_filter_edit(event: MessageCallback, context: MemoryContext):
    service_id = event.callback.payload.split('_')[1]
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=event.callback.user.user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    services_filter = data.get("services_filter", [])
    page = data.get("services_page", 0)
    query = data.get("services_search_query")
    if service_id in services_filter:
        services_filter.remove(service_id)
    else:
        services_filter.append(service_id)
    await context.update_data(services_filter=services_filter)
    org_id = data.get("choosen_org_id")
    services = await get_services(event.callback.user.user_id, org_id=org_id)
    count = len(services_filter)
    text = f"Выберите услуги из списка:\n<i>Выбрано: {count}</i>" if count else "Выберите услуги из списка:"
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=text,
        attachments=[services_kb(int(group_chat_id), services, services_filter, page=page, query=query)],
        parse_mode=ParseMode.HTML
    )

@settings_router.message_callback(
    F.callback.payload == "services_search",
    SetSettings.services_filter
)
async def services_search_start(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    await context.update_data(services_search_wait=True)
    await bot.send_message(
        user_id=user_id,
        text="Введите часть названия услуги для поиска.",
        attachments=[services_search_prompt_kb(int(group_chat_id))]
    )

@settings_router.message_callback(
    F.callback.payload.startswith("services_page_"),
    SetSettings.services_filter
)
async def services_change_page(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    services_filter = data.get("services_filter", [])
    query = data.get("services_search_query")
    try:
        page = int(event.callback.payload.split("_")[-1])
    except ValueError:
        page = 0
    await context.update_data(services_page=page)
    org_id = data.get("choosen_org_id")
    services = await get_services(user_id, org_id=org_id)
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=event.message.body.text,
        attachments=[services_kb(int(group_chat_id), services, services_filter, page=page, query=query)]
    )

@settings_router.message_created(SetSettings.services_filter)
async def services_search_input(event: MessageCreated, context: MemoryContext):
    user_id = event.message.sender.user_id
    data = await context.get_data()
    if not data.get("services_search_wait"):
        return
    query = (event.message.body.text or "").strip()
    services_filter = data.get("services_filter", [])
    await context.update_data(
        services_search_query=query,
        services_search_wait=False,
        services_page=0,
    )
    group_chat_id = data.get("group_settings_start")
    org_id = data.get("choosen_org_id")
    services = await get_services(user_id, org_id=org_id)
    await bot.send_message(
        user_id=user_id,
        text="Результаты поиска по услугам:",
        attachments=[services_kb(int(group_chat_id), services, services_filter, page=0, query=query)] if group_chat_id else [],
    )

@settings_router.message_callback(
    F.callback.payload == "services_search_back",
    SetSettings.services_filter
)
async def services_search_back(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    services_filter = data.get("services_filter", [])
    await context.update_data(services_search_wait=False, services_search_query=None, services_page=0)
    org_id = data.get("choosen_org_id")
    services = await get_services(user_id, org_id=org_id)
    await bot.delete_message(message_id=event.message.body.mid)
    # count = len(services_filter)
    # text = f"Выберите услуги из списка:\n<i>Выбрано: {count}</i>" if count else "Выберите услуги из списка:"
    # await bot.send_message(
    #     user_id=user_id,
    #     text=text,
    #     attachments=[services_kb(services, services_filter, page=0)],
    #     parse_mode=ParseMode.HTML
    # )

# =========================================================
# Типы регистрации
# =========================================================
@settings_router.message_callback(F.callback.payload == 'by_regtype')
async def set_regtype_filter(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    regtype_filters = data.get("regtype_filter", [])
    await context.set_state(SetSettings.regtype_filter)
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=event.message.body.text,
        attachments=[regtype_kb(int(group_chat_id), regtype_filters)]
    )

@settings_router.message_callback(
    F.callback.payload.startswith('regtype_'),
    SetSettings.regtype_filter
)
async def set_regtype_filter_edit(event: MessageCallback, context: MemoryContext):
    regtype_id = event.callback.payload.split('_')[1]
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=event.callback.user.user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    regtype_filter = data.get("regtype_filter", [])
    if regtype_id in regtype_filter:
        regtype_filter.remove(regtype_id)
    else:
        regtype_filter.append(regtype_id)
    await context.update_data(regtype_filter=regtype_filter)
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=event.message.body.text,
        attachments=[regtype_kb(int(group_chat_id), regtype_filter)]
    )

# =========================================================
# Сброс и возврат к главному меню
# =========================================================
@settings_router.message_callback(F.callback.payload.startswith("reset_setting"))
async def reset_filter(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    parts = event.callback.payload.split("_")
    type_setting = (parts[2] if len(parts) > 2 else "") + "_filter"
    data = await context.get_data()
    if type_setting == "sectors_filter":
        await context.update_data(sectors_filter=[])
    elif type_setting == "houses_filter":
        await context.update_data(houses_filter=[])
    elif type_setting == "services_filter":
        await context.update_data(services_filter=[])
    elif type_setting == "regtype_filter":
        await context.update_data(regtype_filter=[])
    elif type_setting == "all_filter":
        chat_id = data.get("group_settings_start")
        decision_filter = {
            "is_emergency": 0, "is_paid": 0, "is_immediate": 0,
            "is_guarantee": 0, "is_empty_user": 0,
        }
        await context.clear()
        await context.set_state(SetSettings.group_settings_start)
        # Полный сброс: очищаем все фильтры и помечаем контекст как загруженный,
        # чтобы _ensure_context_loaded больше не подтягивал старые настройки из API.
        await context.update_data(
            group_settings_start=chat_id,
            decision_filter=decision_filter,
            sectors_filter=[],
            houses_filter=[],
            services_filter=[],
            regtype_filter=[],
            _loaded=True,
        )
    data = await context.get_data()
    decision_filter = data.get("decision_filter") or {
        "is_emergency": 0, "is_paid": 0, "is_immediate": 0, "is_guarantee": 0, "is_empty_user": 0
    }
    sectors = data.get('sectors_filter', []) or []
    houses = data.get('houses_filter', []) or []
    services = data.get('services_filter', []) or []
    regtypes = data.get('regtype_filter', []) or []
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    await context.set_state(SetSettings.group_settings_start)
    try:
        await bot.edit_message(
            message_id=event.message.body.mid,
            text=event.message.body.text,
            attachments=[main_kb(
                chat_id=int(group_chat_id),
                checked=decision_filter,
                sectors_count=len(sectors),
                houses_count=len(houses),
                services_count=len(services),
                regtypes_count=len(regtypes),
            )],
        )
    except Exception as e:
        logger.info(f"Can't switch the keyboard {e}")

@settings_router.message_callback(F.callback.payload == "save_setting")
async def save_setting_step(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    if not await _ensure_context_loaded(user_id, context):
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    data = await context.get_data()
    group_chat_id = data.get("group_settings_start")
    if not group_chat_id:
        await bot.send_message(user_id=user_id, text="⚠️ Сессия устарела. Отправьте /settings в группе.")
        return
    decision_filter = data.get("decision_filter") or {
        "is_emergency": 0, "is_paid": 0, "is_immediate": 0, "is_guarantee": 0, "is_empty_user": 0
    }
    sectors = data.get('sectors_filter', []) or []
    houses = data.get('houses_filter', []) or []
    services = data.get('services_filter', []) or []
    regtypes = data.get('regtype_filter', []) or []
    await bot.edit_message(
        message_id=event.message.body.mid,
        text="Настройки уведомлений для группового чата. Измените параметры и нажмите \"Сохранить и запустить бота\".",
        attachments=[main_kb(
            chat_id=int(group_chat_id),
            checked=decision_filter,
            sectors_count=len(sectors),
            houses_count=len(houses),
            services_count=len(services),
            regtypes_count=len(regtypes),
        )],
    )
    await context.set_state(SetSettings.group_settings_start)

# =========================================================
# Сохранение
# =========================================================
@settings_router.message_callback(F.callback.payload == 'save_settings')
async def save_settings_final(event: MessageCallback, context: MemoryContext):
    user_id = event.callback.user.user_id
    await _ensure_context_loaded(user_id, context)
    data = await context.get_data()
    group_chat_id = data.get('group_settings_start')
    if not group_chat_id:
        if not data.get('session_expired_sent'):
            await bot.send_message(
                user_id=user_id,
                text=(
                    '⚠️ Сессия настройки устарела (бот был перезапущен).\n\n'
                    'Пожалуйста, отправьте /settings в групповом чате заново.'
                ),
            )
            await context.update_data(session_expired_sent=True)
        return
    org_id = data.get("choosen_org_id")
    if not org_id:
        org_data = await get_user_info(user_id)
        org_id = org_data.get('org_id')
    sectors = data.get('sectors_filter') or []
    houses = data.get('houses_filter') or []
    services = data.get('services_filter') or []
    regtypes = data.get('regtype_filter') or []
    decisions = data.get('decision_filter') or {
        'is_emergency': 0,
        'is_paid': 0,
        'is_immediate': 0,
        'is_guarantee': 0,
        'is_empty_user': 0
    }
    # Если контекст пуст — не пытаемся восстанавливать без chat_id в payload.
    # Пользователь должен повторно открыть /settings в группе.
    json_data = {
        "org_id": int(org_id) if org_id else None,
        "chat_id": str(group_chat_id),
        'sectors': sectors,
        'houses': houses,
        'services': services,
        'registration_types': regtypes,
        'channel_type_id': 2,
        **decisions,
    }
    if not json_data["org_id"]:
        await bot.send_message(user_id=user_id, text="⚠️ Не удалось определить организацию. Откройте /start и выберите компанию, затем /settings.")
        return
    await set_chat_params(json_data)
    success_text = (
        "Настройки успешно применены. Если вы хотите перенастроить фильтрацию — "
        "отправьте /settings в чате группы."
    )
    await bot.send_message(user_id=user_id, text=success_text)
    await bot.send_message(
        chat_id=group_chat_id,
        text="Меня настроили. \U0001F973\n\nУже слежу за заявками."
    )