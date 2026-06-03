import asyncio
import sys

from armada.__init__ import bot, logger
from armada.__loader__ import load_modules

imported_modules = load_modules()

logger.info(
    "All plugins loaded successfully. Modules: %s",
    imported_modules,
)

try:
    bot.run()
    
except Exception as e:
    logger.critical(
        "Bot failed to start or crashed: %s",
        e,
        exc_info=True,
    )
    sys.exit(1)