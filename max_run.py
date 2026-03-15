import asyncio
from create_bot import bot, dp, logger
from handlers.start import start_router
from handlers.appeals import appeal_router
from handlers.emergency import emergency_router
from handlers.makeappeal import mkappeal_router
from handlers.metering_device import metering_router
from handlers.settings import settings_router
from handlers.admin_panel import admin_router
from handlers.supervisor_panel import supervisor_router
from handlers.main_menu import menu_router
from handlers.notify_channel import router as notify_router
from conf.helpers import set_commands
from conf.connect import close_clients
from filters.is_dialog import  FilterDialogChat
from filters.is_admin import IsAdmin
from filters.is_grand_user import IsGrandUser
from create_bot import admins
from handlers.quick_actions import quick_actions_router
from logs.raw_middle_logger import LoggingMiddleware

async def main():
    # dp.include_routers(quick_actions_router)
    dp.middleware(LoggingMiddleware())
    admin_router.filter(IsAdmin())
    dp.include_routers(admin_router)
    start_router.filter(FilterDialogChat())
    dp.include_routers(notify_router)
    dp.include_routers(start_router)
    dp.include_routers(menu_router)
    dp.include_routers(appeal_router)
    emergency_router.filter(IsGrandUser())
    dp.include_routers(emergency_router)
    dp.include_routers(mkappeal_router)
    dp.include_routers(metering_router)
    settings_router.filter(IsGrandUser())
    dp.include_routers(settings_router)
    dp.include_routers(supervisor_router)
    try:
        await bot.delete_webhook()
        await set_commands(bot)
        logger.info("🤖 Бот запущен и готов к работе")
        await dp.start_polling(bot, skip_updates=True)
    except Exception as e:
        logger.exception(f"Критическая ошибка {e}")
    finally:
        await close_clients()
        await bot.session.close()
        logger.info("🛑 Бот остановлен, сессия закрыта")


if __name__ == "__main__":
    asyncio.run(main())