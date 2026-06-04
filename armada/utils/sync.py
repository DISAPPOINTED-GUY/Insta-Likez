import asyncio
import logging
import time
from datetime import datetime, timezone

from armada.__init__ import orders_collection, logger
from armada.utils.panel_client import PanelClient

# Status mapping to standardize values to the exact required set:
# Pending, Processing, Partial, Completed, Canceled, Failed, VerificationRequired
STATUS_MAP = {
    "Pending": "Pending",
    "Processing": "Processing",
    "Inprogress": "Processing",
    "In Progress": "Processing",
    "Partial": "Partial",
    "Completed": "Completed",
    "Canceled": "Canceled",
    "Cancelled": "Canceled",
    "Failed": "Failed"
}

_sync_task = None

async def start_background_sync(bot):
    """
    Launches the background order status synchronization loop.
    Guarantees a singleton worker task across reloads/reconnections.
    """
    global _sync_task
    if _sync_task is not None and not _sync_task.done():
        logger.info("Background order sync task is already running (singleton).")
        return
    
    _sync_task = asyncio.create_task(run_periodic_sync(bot))
    logger.info("Background order sync task started successfully.")

async def run_periodic_sync(bot):
    logger.info("Background order status sync worker loop running...")
    while True:
        try:
            await check_active_orders()
        except Exception:
            logger.exception("Error occurred during background order status sync")
        await asyncio.sleep(60)

async def check_active_orders():
    # Poll orders that are Pending, Processing, or VerificationRequired
    active_orders = await orders_collection.find({
        "status": {"$in": ["Pending", "Processing", "VerificationRequired"]}
    }).to_list(None)

    if not active_orders:
        return

    # Only poll order IDs that are valid digits (meaning they have been placed on SMM panel)
    valid_orders = [o for o in active_orders if str(o.get("order_id", "")).isdigit()]
    if not valid_orders:
        return

    client = PanelClient()
    order_ids = [str(o["order_id"]) for o in valid_orders]
    
    logger.info("Syncing SMM statuses for %d orders...", len(order_ids))
    
    # Try multiStatus first
    res = None
    try:
        res = await client.multiStatus(order_ids)
    except Exception:
        logger.warning("multiStatus API call failed. Falling back to individual status checks.")

    now = datetime.now(timezone.utc)

    if isinstance(res, dict) and "error" not in res:
        # Success via multiStatus
        for oid, details in res.items():
            if isinstance(details, dict) and "status" in details:
                await update_order_status(oid, details, now)
    else:
        # Fallback to individual status checks
        for order in valid_orders:
            oid = str(order["order_id"])
            try:
                details = await client.status(oid)
                if isinstance(details, dict) and "status" in details and "error" not in details:
                    await update_order_status(oid, details, now)
            except Exception:
                logger.warning("Failed to check status for individual order: %s", oid)

async def update_order_status(order_id: str, details: dict, now: datetime):
    raw_status = details.get("status", "").strip().title()
    new_status = STATUS_MAP.get(raw_status, raw_status)
    
    # Get current order status from DB
    order = await orders_collection.find_one({"order_id": order_id})
    if not order:
        return

    current_status = order.get("status")
    if current_status != new_status:
        logger.info("Order %s status changed: %s -> %s", order_id, current_status, new_status)
        await orders_collection.update_one(
            {"order_id": order_id},
            {
                "$set": {
                    "status": new_status,
                    "updated_at": now,
                    "charge": details.get("charge"),
                    "remains": details.get("remains"),
                    "start_count": details.get("start_count"),
                },
                "$push": {
                    "status_history": {"status": new_status, "time": now}
                }
            }
        )
