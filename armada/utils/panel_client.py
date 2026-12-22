import asyncio
import aiohttp
import logging
from armada.__init__ import PANEL_URI, PANEL_API_KEY

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT = aiohttp.ClientTimeout(total=30)
_SHARED_SESSION: aiohttp.ClientSession | None = None
_SHARED_SESSION_LOOP: asyncio.AbstractEventLoop | None = None


async def _get_shared_session() -> aiohttp.ClientSession:
    global _SHARED_SESSION, _SHARED_SESSION_LOOP
    loop = asyncio.get_running_loop()
    if _SHARED_SESSION is None or _SHARED_SESSION.closed or _SHARED_SESSION_LOOP is not loop:
        _SHARED_SESSION = aiohttp.ClientSession(timeout=_DEFAULT_TIMEOUT)
        _SHARED_SESSION_LOOP = loop
    return _SHARED_SESSION


class PanelClient:
    def __init__(self, api_url: str = PANEL_URI, api_key: str = PANEL_API_KEY):
        self.api_url = api_url
        self.api_key = api_key
        self.headers = {
            "User-Agent": "Insta-Likez/1.0 (+https://github.com/DISAPPOINTED-GUY/Insta-Likez)"
        }

    async def _post(self, data: dict) -> dict | list:
        if not self.api_url or not self.api_key:
            logger.error("Panel API URL or Key is not configured.")
            return {"error": "API credentials missing"}

        post_data = {"key": self.api_key}
        post_data.update(data)

        # We let exceptions (like ClientError, TimeoutError) propagate to the caller
        # so they can differentiate between explicit API errors (rejections) and network issues.
        session = await _get_shared_session()
        async with session.post(self.api_url, data=post_data, headers=self.headers) as resp:
            if resp.status == 200:
                return await resp.json(content_type=None)
            else:
                text = await resp.text()
                logger.error(f"Panel API request failed with status {resp.status}: {text}")
                # Return special dict so caller knows it's an HTTP issue
                return {"http_error": resp.status, "text": text}

    async def order(self, service_id: int, link: str, quantity: int) -> dict:
        data = {
            "action": "add",
            "service": str(service_id),
            "link": link,
            "quantity": str(quantity)
        }
        res = await self._post(data)
        if isinstance(res, list):
            return {"error": "Unexpected list response from order call"}
        return res

    async def status(self, order_id: int | str) -> dict:
        data = {
            "action": "status",
            "order": str(order_id)
        }
        res = await self._post(data)
        if isinstance(res, list):
            return {"error": "Unexpected list response from status call"}
        return res

    async def multiStatus(self, order_ids: list) -> dict:
        data = {
            "action": "status",
            "orders": ",".join(map(str, order_ids))
        }
        res = await self._post(data)
        if isinstance(res, list):
            # If API returns a list (e.g. error list), convert it or return it
            return {"error": "Unexpected list response from multiStatus call"}
        return res

    async def services(self) -> list | dict:
        data = {
            "action": "services"
        }
        return await self._post(data)

    async def balance(self) -> dict:
        data = {
            "action": "balance"
        }
        res = await self._post(data)
        if isinstance(res, list):
            return {"error": "Unexpected list response from balance call"}
        return res
