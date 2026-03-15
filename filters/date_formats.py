import re
from datetime import datetime


async def time_validate(text) -> bool:
    if not text:
        return False
    time_pattern = r'^([01]?[0-9]|2[0-3]):([0-5][0-9])$'
    return bool(re.fullmatch(time_pattern, text.strip()))


async def check_date_time_shift_format(input_string):
    pattern = r'^\d{4}\-\d{2}\-\d{2} \d{2}:\d{2}$'
    if not re.fullmatch(pattern, input_string):
        return False
    date_part, time_part = input_string.split(' ')
    year, month, day = map(int, date_part.split('-'))
    if year < 1 or month < 1 or month > 12 or day < 1:
        return False
    if month in [4, 6, 9, 11]:
        max_day = 30
    elif month == 2:
        if (year % 400 == 0) or (year % 100 != 0 and year % 4 == 0):
            max_day = 29
        else:
            max_day = 28
    else:
        max_day = 31
    if day > max_day:
        return False
    hours, minutes = map(int, time_part.split(':'))
    return 0 <= hours <= 23 and 0 <= minutes <= 59


async def parse_datetime(dt_str):
    return datetime.strptime(dt_str, "%Y-%m-%d %H:%M")


async def is_start_before_end(start_time_str, end_time_str):
    try:
        start_dt = await parse_datetime(start_time_str)
        end_dt = await parse_datetime(end_time_str)
        return start_dt <= end_dt
    except ValueError:
        return False
