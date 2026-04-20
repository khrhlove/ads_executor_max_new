from maxapi import Router, F
from maxapi.types import (
    Command,
    CommandStart,
    MessageCreated,
    MessageCallback,
    InputMedia,
    Attachment,
)
from maxapi.types.attachments.attachment import ContactAttachmentPayload
from maxapi.context import MemoryContext, StatesGroup, State
from maxapi.enums.parse_mode import ParseMode
from filters.is_grand_user import IsGrandUser
from keyboards.all_kb import start_keyboard, main_menu, orgs_select_keyboard
from utils.auth import (
    registration,
    get_permission,
    get_ads_users_by_max_chat_id,
)
from utils.guides import guide_send, guide_pages
from keyboards.guide_kb import guide_keyboard
from utils.notify import notify_configure, notify_switcher
from conf.configure import support_number, adm_chat
from filters.is_user import IsUser
from create_bot import bot
from logs.log_collector import get_logger
import asyncio
from handlers.main_menu import main_state
from filters.is_start import IsStartCommand


class GetAuth(StatesGroup):
    log_in = State()


start_router = Router()

logger = get_logger("start")


def _build_orgs_info(users: list[dict]) -> list[dict]:
    """
    Приводит список записей АДС к виду уникальных организаций.
    При дублировании org_id — берём первую запись.
    """
    seen_org_ids: set = set()
    orgs: list[dict] = []

    for u in users:
        org_id = u.get("org_id")
        if org_id is None:
            continue

        if int(org_id) in seen_org_ids:
            continue
        seen_org_ids.add(int(org_id))

        orgs_list = u.get("orgs") or []
        short_name = f"Организация {org_id}"
        if isinstance(orgs_list, list):
            for org in orgs_list:
                if org.get("id") == int(org_id):
                    short_name = org.get("ShortName") or f"Организация {org_id}"
                    break

        role_dict = u.get("role") or {}
        role_name = next(iter(role_dict.values()), "")

        orgs.append({
            "user_id": u.get("id"),
            "org_id": org_id,
            "short_name": short_name,
            "role_name": role_name,
        })

    return orgs

async def _send_main_menu_with_org(
    event: MessageCreated,
    context: MemoryContext,
    org_short_name: str,
    back_text: str,
) -> None:
    """
    Унифицированная отправка приветствия и перехода в главное меню.
    """
    sent = await event.message.answer(
        f"Организация 🏢\n"
        f"<b>{org_short_name}</b>\n\n"
        f"{back_text}",
        parse_mode=ParseMode.HTML,
    )
    await asyncio.sleep(3)
    await bot.delete_message(message_id=sent.message.body.mid)
    await context.set_state(main_state)
    await event.message.reply("Выберите действие!", attachments=[main_menu()])

async def _show_orgs_choice(
    event: MessageCreated,
    context: MemoryContext,
    orgs: list[dict],
    is_switch: bool = False,
) -> None:
    """
    Показывает пользователю список организаций для выбора.
    """
    lines: list[str] = ["Нашел вас в организациях", ""]
    for o in orgs:
        short_name = o.get("short_name") or f"Организация {o.get('org_id')}"
        role_name = o.get("role_name") or ""
        lines.append(f"• {short_name} - <b>{role_name}</b>")
    lines.append("")
    lines.append("<i>Выберите нужную</i>👇")
    text = "\n".join(lines)

    # Сохраняем варианты в контекст, чтобы не перезапрашивать API
    mapping = {
        int(o["org_id"]): {
            "short_name": o.get("short_name") or "",
            "role_name": o.get("role_name") or "",
            "user_id": o.get("user_id"),  # ← добавить
        }
        for o in orgs
        if o.get("org_id") is not None
    }
    await context.update_data(orgs_choices=mapping)

    await event.message.answer(
        text,
        parse_mode=ParseMode.HTML,
        attachments=[orgs_select_keyboard(orgs)],
    )
    if is_switch:
        logger.info(
            f"User {event.message.sender.user_id} re-selects organization "
            f"from {len(orgs)} variants"
        )
    else:
        logger.info(
            f"User {event.message.sender.user_id} selects organization "
            f"from {len(orgs)} variants on first auth"
        )

@start_router.message_created(IsStartCommand())
async def hello(event: MessageCreated, context: MemoryContext) -> None:
    """
    Обработчик команды /start
    commands_info: Запускает регистрацию для работы с ботом
    """
    user_id = event.message.sender.user_id

    # Пытаемся найти пользователя по max_chat_id и ролям
    ads_users = await get_ads_users_by_max_chat_id(user_id)
    data = await context.get_data()
    chosen_org_id = data.get("choosen_org_id")

    if not ads_users:
        # В АДС нет ни одной записи с этим max_chat_id — просим контакт
        await event.message.answer(
            text=(
                "Здравствуйте, давайте знакомиться.\U0001F600\n\n"
                "Я Ваш персональный помощник по работе "
                f"с сервисом <b>АДС365</b>.\n\n<b>{event.message.sender.first_name} "
                f"</b>, для работы "
                "необходимо войти, пожалуйста, поделитесь вашим контактом для входа."
            ),
            parse_mode=ParseMode.HTML,
            attachments=[start_keyboard()],
        )
        logger.info(
            f"New user start work id: {user_id}, "
            f"Name: {event.message.sender.first_name}"
        )
        await context.set_state(GetAuth.log_in)
        await event.message.delete()
        return

    # Пользователь уже известен АДС
    orgs = _build_orgs_info(ads_users)

    def find_org_by_id(oid: int | None):
        if oid is None:
            return None
        for o in orgs:
            if int(o.get("org_id") or 0) == int(oid):
                return o
        return None

    # Если организация уже выбрана раньше
    if chosen_org_id:
        current = find_org_by_id(chosen_org_id)
        if current is None:
            # Раньше выбранная организация исчезла
            if len(orgs) == 1:
                new_org = orgs[0]
                await context.update_data(choosen_org_id=new_org["org_id"],choosen_user_id=new_org["user_id"])
                await _send_main_menu_with_org(
                    event,
                    context,
                    new_org.get("short_name") or f"Организация 🏢\n{new_org['org_id']}",
                    (
                        "Здравствуйте, если нужна помощь напишите /guide\n"
                        "Если захотите сменить организацию напишите /chorg"
                    ),
                )
                return

            # Осталось несколько организаций — даём выбрать
            await _show_orgs_choice(event, context, orgs, is_switch=True)
            return

        # Организация актуальна — просто приветствуем
        await _send_main_menu_with_org(
            event,
            context,
            current.get("short_name") or f"Организация {current['org_id']}",
            (
                "С возвращением 👋\n\n"
                "Если нужна помощь напишите /guide\n"
                "Если хотите сменить организацию напишите /chorg"
            ),
        )
        return

    # Организация ещё не выбрана
    if len(orgs) == 1:
        current = orgs[0]
        await context.update_data(choosen_org_id=current["org_id"],choosen_user_id=current["user_id"])
        await _send_main_menu_with_org(
            event,
            context,
            current.get("short_name") or f"Организация {current['org_id']}",
            (
                "С возвращением 👋\n\n"
                
                "Если нужна помощь напишите /guide\n"
                "Если хотите сменить организацию напишите /chorg"
            ),
        )
        return

    # Несколько организаций — просим выбрать
    await _show_orgs_choice(event, context, orgs, is_switch=False)

@start_router.message_created(GetAuth.log_in, F.message.body.attachments[0].type == "contact")
async def get_auth(event: MessageCreated, context: MemoryContext):
    """Обработка контакта при авторизации"""
    if event.message.body.attachments[0].payload.vcf_info:
        message_to_edit = await event.message.answer(
            "Секунду, ищу Вас в АДС \U0000231B"
        )
        await bot.send_action(event.message.sender.user_id) 
        logger.info(
            f'Try to registration by {event.message.sender.user_id}, '
            f'with data {event.message.body.attachments[0].payload.vcf_info}'
        )
        status, user_name, users = await registration(event)
        data = await context.get_data()
        is_change_org = bool(data.get("change_org"))
        if status == 0: 
            logger.info(
                f'Can not find user {event.message.sender.user_id}, '  # ИСПРАВЛЕНО
                f'with data {event.message.body.attachments[0].payload.vcf_info}'
            )
            await bot.edit_message(
                message_to_edit.message.body.mid,
            "Извините, ваш номер телефона не зарегистрирован в сервисе АДС365.\n\n"
            "Сначала вам необходимо добавить учётную запись с вашим номером телефона "
            "в сервис АДС365 в раздел "
            "<a href=\"https://lk.ads365.ru/users\">Пользователи</a>."
            )
        elif status in (1, 2):
            # Есть хотя бы одна валидная запись в АДС
            orgs = _build_orgs_info(users)
            if not orgs:
                logger.info(
                    f"Registration OK but no valid orgs for {event.message.sender.user_id}"
                )
                await bot.edit_message(
                    message_to_edit.message.body.mid,
                    "Учетная запись найдена, но нет доступных организаций для работы.",
                )
                await context.set_state()
                return

            # Ветка смены организации через /chorg
            if is_change_org:
                await context.update_data(
                    change_org=False,
                    org_prompt_mid=message_to_edit.message.body.mid,
                )
                await bot.edit_message(
                    message_to_edit.message.body.mid,
                    "Нашёл несколько ваших учётных записей. "
                    "Пожалуйста, выберите нужную организацию ниже.",
                )
                # Даже если одна запись – даём возможность переустановить org_id через единое место
                await _show_orgs_choice(event, context, orgs, is_switch=True)
                return

            # Обычная первичная авторизация
            if len(orgs) == 1:
                # Одна организация — сразу выбираем её и ведём в меню
                org = orgs[0]
                await context.update_data(choosen_org_id=org["org_id"],choosen_user_id=org["user_id"])
                await bot.edit_message(
                    message_to_edit.message.body.mid,
                    (
                            "Организация 🏢\n"
                            f"<b>{org.get('short_name') or f'ID {org['org_id']}'}</b>\n\n"
                            "С возвращением 👋\n\n"
                            "Если нужна помощь напишите /guide\n"
                            "Если хотите сменить организацию напишите /chorg"
                    ),
                    parse_mode=ParseMode.HTML,
                )
                await guide_send(event)
                await notify_configure(event)
                await bot.edit_message(
                    message_to_edit.message.body.mid,
                    "Выберите действие!", attachments=[main_menu()]
                )
                await context.set_state(main_state)
            else:
                # Несколько организаций — даём выбор
                await context.update_data(org_prompt_mid=message_to_edit.message.body.mid)
                await bot.edit_message(
                    message_to_edit.message.body.mid,
                    "Нашёл несколько ваших учётных записей. "
                    "Пожалуйста, выберите нужную организацию ниже.",
                )
                await _show_orgs_choice(event, context, orgs, is_switch=False)


    else:
        await event.message.answer('Нельзя отправлять чужие контакты!')
        await bot.send_message(
            chat_id=adm_chat,
            text=(
                f"Несанкционированная подмена номера клиента "
                f"{event.message.body.attachments[0].payload.max_info}, "
                f"пользователем {event.message.sender.user_id} - {event.message.sender.first_name}"  # ИСПРАВЛЕНО
            )
        )
    await context.set_state()

@start_router.message_created(GetAuth.log_in)
async def request_auth(event: MessageCreated):
    """Уведомление об отправке неправильного типа данных при авторизации"""
    await event.message.answer(text=(
        "Чтобы я нашел все ваши учетные записи в АДС 🔎\n\n"
        "Пожалуйста, нажмите кнопку 'Поделиться контактом'"
    ), attachments=[start_keyboard()]
    )

@start_router.message_created(Command("guide"))
async def open_guide(event: MessageCreated):
    """
    Обработчик команды /guide
    commands_info: Открывает обучающий материал по работе с ботом
    """
    await guide_send(event)

@start_router.message_callback(F.callback.payload.startswith("page_guide"))
async def guide_page_selector(event: MessageCallback):
    """Callback обработчик на перелистывание страниц в модуле Guide"""
    page = int(event.callback.payload.split('_')[2])
    await bot.edit_message(
        message_id=event.message.body.mid,
        text=guide_pages[page][1],
        attachments=[InputMedia(guide_pages[page][0]), guide_keyboard(page)],
        parse_mode=ParseMode.HTML
    )

@start_router.message_callback(F.callback.payload.startswith("close_guide"))
async def guide_close(event: MessageCallback):
    """Callback обработчик на закрытие модуля Guide"""
    await bot.delete_message(event.message.body.mid)

@start_router.message_created(Command("support"))
async def support(event: MessageCreated):
    """
    Обработчик команды /support
    commands_info: Техническая поддержка
    """
    vcf_text = f"""BEGIN:VCARD
VERSION:3.0
FN:Техподдержка АДС
TEL:{support_number}
END:VCARD
"""
    contact_payload = ContactAttachmentPayload(vcf_info=vcf_text)
    await event.message.answer(
        text="Техническая поддержка",
        attachments=[Attachment(type="contact", payload=contact_payload)],
    )
    logger.info(f"/support {event.message.sender.user_id}")
    await event.message.delete()


@start_router.message_callback(F.callback.payload == "techsup")
async def support_callback(event: MessageCallback):
    """
    Обработчик кнопки '🆘ТехПоддержка' в главном меню
    """
    vcf_text = f"""BEGIN:VCARD
VERSION:3.0
FN:Техподдержка АДС
TEL:{support_number}
END:VCARD
"""
    contact_payload = ContactAttachmentPayload(vcf_info=vcf_text)
    await event.message.answer(
        text="Техническая поддержка",
        attachments=[Attachment(type="contact", payload=contact_payload)],
    )
    logger.info(f"techsup button {event.callback.user.user_id}")


@start_router.message_created(Command("notify"))
async def notify(event: MessageCreated):
    """
    Обработчик команды /notify
    commands_info: Настройка уведомлений
    """
    await notify_configure(event)

@start_router.message_callback(F.callback.payload.startswith("notify"))
async def notify_cb_handler(event: MessageCallback):
    """Callback обработчик настройки уведомлений"""
    notify_status = event.callback.payload.split('_')[1]
    logger.info(f'Callback from {event.callback.user.user_id}, body: {event.callback.payload}')
    if notify_status == "on":
        await notify_switcher(event)
        await bot.delete_message(event.message.body.mid)
    elif notify_status == "off":
        status = int(event.callback.payload.split("_")[2])
        if status == 0:
            await event.message.answer(
                "Жаль, но я всегда буду рада Вам помочь, если передумаете, то можно"
                " включить уведомления нажав <b>Настроить уведомления</b>",
                parse_mode=ParseMode.HTML
            )
        await bot.delete_message(event.message.body.mid)


@start_router.message_callback(F.callback.payload.startswith("choose_org_"))
async def choose_org_handler(event: MessageCallback, context: MemoryContext):
    """
    Обработчик выбора организации из списка.
    """
    try:
        org_id = int(event.callback.payload.split("_")[2])
    except (IndexError, ValueError):
        await event.answer(new_text="Не удалось определить организацию, попробуйте ещё раз.")
        return

    data = await context.get_data()
    orgs_choices = data.get("orgs_choices") or {}
    org_info = orgs_choices.get(org_id, {})
    short_name = org_info.get("short_name") or f"Организация {org_id}"

    await context.update_data(choosen_org_id=org_id,choosen_user_id=org_info.get("user_id"))

    # Удаляем сообщение со списком организаций
    await event.message.delete()

    # Пытаемся удалить сервисное сообщение "Нашёл несколько ваших учётных записей..."
    org_prompt_mid = data.get("org_prompt_mid")
    if org_prompt_mid:
        try:
            await bot.delete_message(org_prompt_mid)
        except Exception:
            # Если удалить не удалось — просто игнорируем
            pass
        # Очищаем из контекста
        await context.update_data(org_prompt_mid=None)

    # Показываем выбранную организацию и приветствие
    sent = await event.message.answer(
        f"Организация 🏢\n"
        f"<b>{short_name}</b>\n\n"
        "С возвращением 👋\n\n"
        "Если нужна помощь напишите /guide\n"
        "Если хотите сменить организацию напишите /chorg",
        parse_mode=ParseMode.HTML,
    )

    # Небольшая пауза, затем превращаем это же сообщение в главное меню
    await asyncio.sleep(3)
    await bot.edit_message(
        message_id=sent.message.body.mid,
        text="Выберите действие!",
        attachments=[main_menu()],
    )
    await context.set_state(main_state)


@start_router.message_created(Command("chorg"))
async def change_org_command(event: MessageCreated, context: MemoryContext):
    """
    Явная смена организации по запросу пользователя.
    Запрашиваем контакт, ищем все учётки по номеру телефона
    и даём выбрать организацию.
    """
    user_id = event.message.sender.user_id
    # Проверяем, что пользователь вообще авторизован
    if not await get_permission(user_id):
        await event.message.answer(
            "Сначала нужно авторизоваться. Отправьте /start и поделитесь контактом."
        )
        return

    await context.update_data(change_org=True)
    await context.set_state(GetAuth.log_in)
    await event.message.answer(
        "Чтобы сменить организацию, поделитесь вашим контактом.",
        attachments=[start_keyboard()],
    )
