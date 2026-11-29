"""Discord gateway connection (user account) with heartbeat, resume and reconnect."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable

import websockets

from .rest import USER_AGENT

log = logging.getLogger(__name__)

GATEWAY_URL = "wss://gateway.discord.gg/?v=9&encoding=json"
MAX_SIZE = 64 * 1024 * 1024


def identify_payload(token: str) -> dict:
    return {
        "op": 2,
        "d": {
            "token": token,
            "capabilities": 16381,
            "properties": {
                "os": "Windows",
                "browser": "Chrome",
                "device": "",
                "system_locale": "de-DE",
                "browser_user_agent": USER_AGENT,
                "browser_version": "131.0.0.0",
                "os_version": "10",
                "release_channel": "stable",
                "client_build_number": 250836,
            },
            "presence": {"status": "online", "since": 0, "activities": [], "afk": False},
            "compress": False,
        },
    }


class Gateway:
    """Keeps one gateway session alive and hands every dispatch (op 0) to `on_dispatch`."""

    def __init__(self, token: str, on_dispatch: Callable[[dict], Awaitable[None]]):
        self._token = token
        self._on_dispatch = on_dispatch
        self.session_id: str | None = None
        self.ready = asyncio.Event()
        self._seq: int | None = None
        self._resume_url: str | None = None

    async def run_forever(self) -> None:
        backoff = 1
        while True:
            try:
                await self._run_once()
                backoff = 1
            except (OSError, websockets.WebSocketException, asyncio.TimeoutError) as exc:
                log.warning("gateway connection lost: %s", exc)
            self.ready.clear()
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)

    async def _run_once(self) -> None:
        resuming = bool(self.session_id and self._resume_url)
        url = f"{self._resume_url}/?v=9&encoding=json" if resuming else GATEWAY_URL
        async with websockets.connect(url, max_size=MAX_SIZE) as ws:
            hello = json.loads(await ws.recv())
            interval = hello["d"]["heartbeat_interval"] / 1000
            if resuming:
                await ws.send(json.dumps({"op": 6, "d": {"token": self._token, "session_id": self.session_id, "seq": self._seq}}))
            else:
                await ws.send(json.dumps(identify_payload(self._token)))
            heartbeat = asyncio.create_task(self._heartbeat(ws, interval))
            try:
                async for raw in ws:
                    if not await self._handle(json.loads(raw), ws):
                        return
            finally:
                heartbeat.cancel()

    async def _handle(self, message: dict, ws) -> bool:
        op = message.get("op")
        if message.get("s") is not None:
            self._seq = message["s"]
        if op == 0:
            kind = message.get("t")
            if kind == "READY":
                self.session_id = message["d"]["session_id"]
                self._resume_url = message["d"].get("resume_gateway_url")
                log.info("gateway ready, session %s", self.session_id)
                self.ready.set()
                return True
            if kind == "RESUMED":
                log.info("gateway resumed")
                self.ready.set()
                return True
            try:
                await self._on_dispatch(message)
            except Exception:  # one bad event must not kill the connection
                log.exception("error handling %s", kind)
        elif op == 1:
            await ws.send(json.dumps({"op": 1, "d": self._seq}))
        elif op == 7:
            log.info("gateway asked to reconnect")
            return False
        elif op == 9:
            log.warning("gateway invalid session, re-identifying")
            if not message.get("d"):
                self.session_id = self._resume_url = None
            return False
        return True

    async def _heartbeat(self, ws, interval: float) -> None:
        while True:
            await asyncio.sleep(interval)
            await ws.send(json.dumps({"op": 1, "d": self._seq}))
