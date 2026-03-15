# logs/log_collector.py
import logging
import logging.config
from datetime import datetime
import os
import re

LOG_DIR = "logs"
MAX_BYTES = 10 * 1024 * 1024
BACKUP_COUNT = 5

os.makedirs(LOG_DIR, exist_ok=True)
today_str = datetime.now().strftime("%d_%m_%Y")

# ---- Переключатель ----
VERBOSE_CONSOLE = False  # True = подробный лог в консоль, False = короткий


class NoTracebackFilter(logging.Filter):
    """Убирает traceback из записей для консоли."""
    def filter(self, record: logging.LogRecord) -> bool:
        record.exc_info = None
        record.exc_text = None
        return True

class MaskSensitiveFilter(logging.Filter):
    """Маскирует чувствительные заголовки в логах HTTP-запросов."""

    # --- Паттерны для строкового представления заголовков ---
    _BEARER_RE = re.compile(
        r"('authorization'\s*:\s*)'Bearer\s+[^']+'",
        re.IGNORECASE
    )
    _CSRF_RE = re.compile(
        r"('cookie'\s*:\s*)'[^']+'",
        re.IGNORECASE
    )
    _SET_COOKIE_RE = re.compile(
        r"('set-cookie'\s*:\s*)'[^']+'",
        re.IGNORECASE
    )
    _KEEP_ALIVE_RE = re.compile(
        r"('connection'\s*:\s*)'keep-alive[^']*'",
        re.IGNORECASE
    )

    # --- Чувствительные ключи для dict-представления ---
    _SENSITIVE_KEYS = {"authorization", "cookie", "set-cookie", "connection"}

    def _mask_str(self, text: str) -> str:
        text = self._BEARER_RE.sub(r"\1'Bearer ***'", text)
        text = self._CSRF_RE.sub(r"\1'***'", text)
        text = self._SET_COOKIE_RE.sub(r"\1'***'", text)
        text = self._KEEP_ALIVE_RE.sub(r"\1'***'", text)
        return text

    def _mask_dict(self, d: dict) -> dict:
        """Маскирует чувствительные ключи в словаре заголовков."""
        result = {}
        for k, v in d.items():
            if k.lower() in self._SENSITIVE_KEYS:
                result[k] = "***"
            else:
                result[k] = v
        return result

    def filter(self, record: logging.LogRecord) -> bool:
        # Маскировка строкового сообщения
        if isinstance(record.msg, str):
            record.msg = self._mask_str(record.msg)

        # Маскировка аргументов (в т.ч. dict заголовков)
        if record.args:
            try:
                args = list(record.args) if isinstance(record.args, tuple) else [record.args]
                masked = []
                for a in args:
                    if isinstance(a, str):
                        masked.append(self._mask_str(a))
                    elif isinstance(a, dict):
                        masked.append(self._mask_dict(a))
                    else:
                        masked.append(a)
                record.args = tuple(masked)
            except Exception:
                pass

        return True

_dict_config = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "full": {
            "format": "%(levelname)s | %(name)s | %(asctime)s | %(lineno)s | %(message)s",
            "datefmt": "%Y-%m-%d %H:%M:%S",
        },
        "short": {
            "format": "%(levelname)s | %(name)s | %(asctime)s | %(lineno)s | %(message)s",
            "datefmt": "%Y-%m-%d %H:%M:%S",
        },
    },
    "filters": {
        "no_traceback": {
            "()": NoTracebackFilter,
        },
        "mask_sensitive": {
            "()": MaskSensitiveFilter,
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "level": "DEBUG" if VERBOSE_CONSOLE else "INFO",
            "formatter": "full" if VERBOSE_CONSOLE else "short",
            "filters": ["mask_sensitive"] if VERBOSE_CONSOLE else ["no_traceback", "mask_sensitive"],
        },
        "main_file": {
            "class": "logging.handlers.RotatingFileHandler",
            "level": "DEBUG",
            "formatter": "full",
            "filename": os.path.join(LOG_DIR, f"logger_{today_str}.log"),
            "mode": "a",
            "maxBytes": MAX_BYTES,
            "backupCount": BACKUP_COUNT,
            "encoding": "utf-8",
            "filters": ["mask_sensitive"],
        },
        "error_file": {
            "class": "logging.handlers.RotatingFileHandler",
            "level": "ERROR",
            "formatter": "full",
            "filename": os.path.join(LOG_DIR, f"tg_error_{today_str}.log"),
            "mode": "a",
            "maxBytes": MAX_BYTES,
            "backupCount": BACKUP_COUNT,
            "encoding": "utf-8",
            "filters": ["mask_sensitive"],
        },
    },
    "loggers": {
        "module_logger": {
            "level": "DEBUG",
            "handlers": ["console", "main_file", "error_file"],
            "propagate": False,
        }
    },
}



def get_logger(name: str) -> logging.Logger:
    logging.config.dictConfig(_dict_config)
    return logging.getLogger(f"module_logger.{name}")