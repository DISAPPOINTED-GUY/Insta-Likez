import asyncio
import sys

from armada.__init__ import bot, logger
from armada.__loader__ import load_modules

imported_modules = load_modules()

logger.info(
    "All plugins loaded successfully. Modules: %s",
    imported_modules,
)


def log_dispatcher_state() -> None:
    dispatcher = bot.dispatcher
    logger.info("Runtime dispatcher groups: %s", len(getattr(dispatcher, "groups", {})))
    for group_number, handlers in getattr(dispatcher, "groups", {}).items():
        logger.info("Dispatcher group %s has %s handlers", group_number, len(handlers))
        for handler in handlers:
            callback = getattr(handler, "callback", None)
            logger.info(
                "Dispatcher handler | group=%s | type=%s | name=%s | filters=%s",
                group_number,
                type(handler).__name__,
                getattr(callback, "__name__", None),
                getattr(handler, "filters", None),
            )


async def main():
    await bot.start()
    await asyncio.sleep(0)
    log_dispatcher_state()

    me = await bot.get_me()

    logger.info(
        "Connected to bot: %s",
        me.first_name or me.username
    )

    await asyncio.Event().wait()


try:
    asyncio.run(main())

except Exception as e:
    logger.critical(
        "Bot failed to start or crashed: %s",
        e,
        exc_info=True,
    )
    sys.exit(1)