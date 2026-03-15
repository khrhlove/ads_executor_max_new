from maxapi.bot import Bot
from maxapi.types import BotCommand


async def set_commands(bot: Bot):
    commands = [
        BotCommand(name="/start",   description="Начало работы/Авторизация"),
        BotCommand(name="/in_work", description="Обращения в работе"),
        BotCommand(name="/support", description="Техническая поддержка"),
        BotCommand(name="/guide",   description="Обучающие материалы"),
        BotCommand(name="/main",    description="Главное меню"),
        BotCommand(name="/notify",  description="Настройка уведомлений"),
    ]
    # await bot.set_my_commands(*commands)
