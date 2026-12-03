from asyncio import sleep, to_thread
from os import environ
from time import time

from aiofiles import open as aiopen
from aiofiles.os import path as aiopath
from niquests import get as rget
from niquests import patch as rpatch
from niquests import post as rpost

from .. import LOGGER, bot_loop
from ..core.config_manager import Config


TUNNEL_URL_FILE = environ.get("TUNNEL_URL_FILE", "/data/tunnel_url.txt")
UPTIMEROBOT_API = "https://api.uptimerobot.com/v3"
RETRY_AFTER = 120


async def _read_tunnel_url():
    try:
        if not await aiopath.isfile(TUNNEL_URL_FILE):
            return None
        async with aiopen(TUNNEL_URL_FILE, "r") as f:
            url = (await f.read()).strip()
        return url or None
    except Exception as e:
        LOGGER.warning(f"tunnel_monitor: read failed: {e}")
        return None


def _uptimerobot_sync(url, key, name):
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    resp = rget(f"{UPTIMEROBOT_API}/monitors", headers=headers, timeout=20)
    resp.raise_for_status()
    body = resp.json()
    items = body.get("data") or body.get("monitors") or []
    monitor = next((m for m in items if m.get("friendlyName") == name), None)
    if monitor is None:
        resp = rpost(
            f"{UPTIMEROBOT_API}/monitors",
            headers=headers,
            json={"friendlyName": name, "url": url, "type": "HTTP", "interval": 300},
            timeout=20,
        )
        resp.raise_for_status()
        return "created"
    if monitor.get("url") != url:
        resp = rpatch(
            f"{UPTIMEROBOT_API}/monitors/{monitor['id']}",
            headers=headers,
            json={"url": url},
            timeout=20,
        )
        resp.raise_for_status()
        return "updated"
    return "unchanged"


async def _tunnel_monitor_loop():
    LOGGER.info("tunnel_monitor: started")
    synced = None
    last_try = 0
    while True:
        try:
            url = await _read_tunnel_url()
            if url and Config.BASE_URL != url:
                Config.BASE_URL = url
                LOGGER.info(f"tunnel_monitor: BASE_URL = {url}")
            key = (Config.UPTIMEROBOT_API_KEY or "").strip()
            name = Config.UPTIMEROBOT_MONITOR_NAME or "TheZake"
            target = (Config.BASE_URL or "").strip().rstrip("/")
            state = (target, key, name)
            if key and target and state != synced and time() - last_try > RETRY_AFTER:
                last_try = time()
                try:
                    result = await to_thread(_uptimerobot_sync, target, key, name)
                    synced = state
                    LOGGER.info(f"tunnel_monitor: uptimerobot {result} for {target}")
                except Exception as e:
                    LOGGER.error(f"tunnel_monitor: uptimerobot sync failed: {e}")
        except Exception as e:
            LOGGER.error(f"tunnel_monitor: {e}")
        await sleep(5)


async def apply_tunnel_url_once():
    url = await _read_tunnel_url()
    if url:
        Config.BASE_URL = url
        LOGGER.info(f"tunnel_monitor: initial BASE_URL = {url}")
    return url


def start_tunnel_monitor():
    bot_loop.create_task(_tunnel_monitor_loop())
    LOGGER.info("tunnel_monitor: background monitor started")
