# g:\oddmeta\oddtts\oddtts\oddtts_log.py
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

from oddtts.oddtts_config import log_file, log_path, log_level

# 日志级别 -> ANSI 颜色码
LEVEL_COLORS = {
    logging.DEBUG:    '\033[36m',     # cyan
    logging.INFO:     '\033[32m',     # green
    logging.WARNING:  '\033[33m',     # yellow
    logging.ERROR:    '\033[31m',     # red
    logging.CRITICAL: '\033[1;31m',   # bold red
}
RESET = '\033[0m'


class _ColoredFormatter(logging.Formatter):
    """带 ANSI 颜色的控制台日志格式化器。"""

    def __init__(self, fmt=None, datefmt=None, use_color=True):
        super().__init__(fmt, datefmt)
        self.use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        raw = super().format(record)
        if not self.use_color:
            return raw
        color = LEVEL_COLORS.get(record.levelno, '')
        if color:
            return f"{color}{raw}{RESET}"
        return raw


def _enable_windows_ansi() -> None:
    """在 Windows 上尝试启用 ANSI 转义码支持（Windows 10+）。"""
    if sys.platform == 'win32':
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
        except Exception:
            pass


_enable_windows_ansi()


def setup_logger(name=None):
    """
    设置并返回一个配置好的日志记录器

    Args:
        name: 日志记录器名称，如果为None则返回根日志记录器

    Returns:
        配置好的日志记录器
    """
    logger = logging.getLogger(name)

    # 避免重复添加处理器
    if logger.handlers:
        return logger

    # 设置日志级别
    logger.setLevel(log_level)

    # 防止日志传播到父日志记录器，避免重复输出
    logger.propagate = False

    log_fmt = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    date_fmt = '%Y-%m-%d %H:%M:%S'

    # 控制台处理器（带颜色）
    console_handler = logging.StreamHandler()
    console_handler.setLevel(log_level)
    console_handler.setFormatter(_ColoredFormatter(log_fmt, date_fmt, use_color=True))
    logger.addHandler(console_handler)

    # 文件处理器（纯文本，无颜色）
    if log_path and log_file:
        # 确保日志目录存在
        os.makedirs(log_path, exist_ok=True)

        log_file_path = os.path.join(log_path, log_file)
        file_handler = RotatingFileHandler(
            log_file_path,
            maxBytes=10*1024*1024,  # 10MB
            backupCount=5,
            encoding='utf-8'
        )
        file_handler.setLevel(log_level)
        file_handler.setFormatter(logging.Formatter(log_fmt, date_fmt))
        logger.addHandler(file_handler)

    return logger

# 创建默认日志记录器
logger = setup_logger('oddtts')

# 导出常用的日志函数
def debug(msg, *args, **kwargs):
    logger.debug(msg, *args, **kwargs)

def info(msg, *args, **kwargs):
    logger.info(msg, *args, **kwargs)

def warning(msg, *args, **kwargs):
    logger.warning(msg, *args, **kwargs)

def error(msg, *args, **kwargs):
    logger.error(msg, *args, **kwargs)

def critical(msg, *args, **kwargs):
    logger.critical(msg, *args, **kwargs)