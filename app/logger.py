import logging
import sys

from app.config import settings

logger = logging.getLogger("key_player_poc")
logger.setLevel(logging.DEBUG if settings.DEBUG else logging.WARNING)
logger.propagate = False

if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(handler)
