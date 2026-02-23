# modules/logger.py — Sistema de log estruturado
import logging
import os
import sys
from datetime import datetime


def setup_logger(run_ts: str) -> logging.Logger:
    from config import LOGS_DIR
    os.makedirs(LOGS_DIR, exist_ok=True)

    log_file = os.path.join(LOGS_DIR, f"arb_{run_ts}.log")
    logger = logging.getLogger("arb")
    logger.setLevel(logging.DEBUG)
    if logger.hasHandlers():
        logger.handlers.clear()

    ff = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(module)-22s | %(message)s",
        "%Y-%m-%d %H:%M:%S"
    )
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(ff)

    cf = logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s", "%H:%M:%S")
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(cf)

    logger.addHandler(fh)
    logger.addHandler(ch)
    logger.info(f"Log iniciado → {log_file}")
    return logger


def get_logger() -> logging.Logger:
    return logging.getLogger("arb")
