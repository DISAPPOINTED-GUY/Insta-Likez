import os
import logging
import asyncio
from pathlib import Path
try:
    from dotenv import load_dotenv
except Exception:
    def load_dotenv(*args, **kwargs):
        return None
from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pymongo import MongoClient
from motor.motor_asyncio import AsyncIOMotorClient
import time
import datetime
from datetime import timezone
from typing import Any, Iterable
from pyrogram.enums import ChatType
from pyrogram.errors import (
 FloodWait,
 PeerIdInvalid
)

# Setup logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

logger = logging.getLogger(__name__)

def _load_project_env_files() -> None:
    project_root = Path(__file__).resolve().parent.parent
    env_file = project_root / ".env"
    if env_file.is_file():
        load_dotenv(dotenv_path=env_file, override=False)


# Load the project root .env file without clobbering externally injected environment variables.
_load_project_env_files()

try:
    # Environment variables (fail fast if missing)
    required_envs = ["EMPERORS", "BOTTOKEN", "MONGO_URI", "API_ID", "API_HASH"]
    missing_envs = [env for env in required_envs if not os.getenv(env)]
    if missing_envs:
        logger.error(f"Missing required environment variables: {', '.join(missing_envs)}")
        raise RuntimeError(f"Missing required environment variables: {', '.join(missing_envs)}")

    EMPERORS = list(map(int, os.getenv("EMPERORS", "").split(",")))

    BOTTOKEN = os.getenv("BOTTOKEN")
    MONGO_URI = os.getenv("MONGO_URI")
    API_ID = int(os.getenv("API_ID"))
    API_HASH = os.getenv("API_HASH")
    PANEL_URI= os.getenv("PANEL_URI")
    PANEL_API_KEY = os.getenv("PANEL_API_KEY")
    LIKES_SERVICE_ID=os.getenv("LIKES_SERVICE_ID")
    VIEWS_SERVICE_ID=os.getenv("VIEWS_SERVICE_ID")
    PROOFS_CHANNEL_ID=os.getenv("PROOFS_CHANNEL_ID")

    MAX_GIVEAWAY_HEARTS = int(os.getenv("MAX_GIVEAWAY_HEARTS", 100000))
    MAX_GIVEAWAY_EYES = int(os.getenv("MAX_GIVEAWAY_EYES", 1000000))
    try:
        USD_TO_INR_RATE = float(os.getenv("USD_TO_INR_RATE", "83.0"))
        if USD_TO_INR_RATE <= 0:
            USD_TO_INR_RATE = 83.0
    except (TypeError, ValueError):
        USD_TO_INR_RATE = 83.0

    WITHDRAWALS_ENABLED = True
    if not LIKES_SERVICE_ID or not VIEWS_SERVICE_ID:
        logger.warning("Withdrawal service IDs (LIKES_SERVICE_ID or VIEWS_SERVICE_ID) are missing. Withdrawals will be disabled.")
        WITHDRAWALS_ENABLED = False

    # MongoDB setup (single instance)
    try:
        mongo_client = MongoClient(MONGO_URI)
        db = mongo_client['bot_database']
        async_mongo_client = AsyncIOMotorClient(MONGO_URI)
        async_db = async_mongo_client['bot_database']
        # legacy stats collection removed (unused)
        user_state_collection = db['user_states']
        async_user_state_collection = async_db['user_states']
        users_collection = async_db['users']
        active_users_collection = async_db['active_users']
        orders_collection = async_db['orders']
        gift_logs_collection = async_db['gift_logs']
        giveaway_keys_collection = async_db['giveaway_keys']

        broadcast_state_collection = async_db['broadcast_state']
        # Compatibility aliases expected by various modules
        # `system_collection` is used by armada.database.system (async operations)
        system_collection = async_db['system']
        # `channels_collection` is the general channels/groups collection
        # used by broadcast and other helpers (distinct on owner_id)
        channels_collection = async_db['channels']
        logger.info("Connected to MongoDB successfully.")
    except Exception as e:
        logger.error(f"Failed to connect to MongoDB: {e}", exc_info=True)
        raise

    # Pyrogram Client
    bot = Client("insta-likez", bot_token=BOTTOKEN, api_id=API_ID, api_hash=API_HASH)

    # Wrap bot.start to load background sync task and database indexes on startup
    _original_start = bot.start
    async def _new_start():
        await _original_start()
        try:
            await async_user_state_collection.create_index("updated_at", expireAfterSeconds=1800)
            await async_user_state_collection.create_index("user_id", unique=True)
            await users_collection.create_index("user_id", unique=True)
            await users_collection.create_index("username")
            await active_users_collection.create_index("user_id", unique=True)
            await orders_collection.create_index([("user_id", 1), ("created_at", -1)])
            await orders_collection.create_index("order_id", unique=True, sparse=True)
            await orders_collection.create_index("status")
            await giveaway_keys_collection.create_index("key", unique=True)
            await gift_logs_collection.create_index("timestamp")
            logger.info("Database indexes initialized successfully.")
        except Exception as e:
            logger.error(f"Failed to initialize database indexes: {e}", exc_info=True)

        try:
            from armada.database.broadcast_state import reset_stale_broadcast_state
            await reset_stale_broadcast_state()
        except Exception as e:
            logger.error(f"Failed to reset stale broadcast state: {e}", exc_info=True)

        from armada.utils.sync import start_background_sync
        await start_background_sync(bot)
    bot.start = _new_start

except Exception as e:
    logger.critical(f"Fatal error during bot initialization: {e}", exc_info=True)
    import sys
    sys.exit(1)

