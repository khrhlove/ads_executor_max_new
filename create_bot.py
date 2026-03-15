from maxapi import Bot, Dispatcher
from logs.log_collector import get_logger
from conf.configure import *
from maxapi.enums.parse_mode import ParseMode

admins = [int(admin_id) for admin_id in admins.split(',')]

# Правильно — используем get_logger из проекта
logger = get_logger("main")

bot = Bot(token=token, parse_mode=ParseMode.HTML)
dp = Dispatcher()