"""Async Discord REST client for driving the Midjourney bot as a user account."""

from __future__ import annotations

import asyncio
import logging
import random
import time
from dataclasses import dataclass

import httpx

from .events import MJ_BOT_ID

log = logging.getLogger(__name__)

API = "https://discord.com/api/v9"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
DISCORD_EPOCH_MS = 1420070400000


def make_nonce() -> str:
    """Snowflake-shaped nonce, like the official client sends."""
    return str(((int(time.time() * 1000) - DISCORD_EPOCH_MS) << 22) | random.randint(0, 4095))


class DiscordError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"Discord HTTP {status}: {body[:300]}")
        self.status = status
        self.body = body


@dataclass(frozen=True)
class UploadedFile:
    """A file staged with Discord's attachment upload API, referenced by index in one request."""

    index: int
    filename: str
    uploaded_filename: str

    def as_attachment(self) -> dict:
        return {"id": str(self.index), "filename": self.filename, "uploaded_filename": self.uploaded_filename}


class DiscordClient:
    def __init__(self, token: str, guild_id: str, channel_id: str, http: httpx.AsyncClient | None = None):
        if not token:
            raise ValueError("MJ_DISCORD_TOKEN is not configured")
        self.guild_id = guild_id
        self.channel_id = channel_id
        self._token = token
        self._http = http or httpx.AsyncClient(timeout=60)
        self._commands: dict[str, dict] | None = None

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        headers = {"Authorization": self._token, "User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
        for attempt in range(4):
            response = await self._http.request(method, f"{API}{path}", headers=headers, **kwargs)
            if response.status_code == 429:
                retry_after = float(response.json().get("retry_after", 1))
                log.warning("discord rate limited on %s, retry in %.1fs", path, retry_after)
                await asyncio.sleep(retry_after + 0.2)
                continue
            if response.status_code >= 400:
                raise DiscordError(response.status_code, response.text)
            return response
        raise DiscordError(429, "rate limited repeatedly")

    # --- commands ------------------------------------------------------------

    async def commands(self, refresh: bool = False) -> dict[str, dict]:
        if self._commands is None or refresh:
            response = await self._request("GET", f"/guilds/{self.guild_id}/application-command-index")
            self._commands = {
                c["name"]: c
                for c in response.json().get("application_commands", [])
                if c.get("application_id") == MJ_BOT_ID
            }
        return self._commands

    def _base(self, session_id: str, nonce: str, kind: int) -> dict:
        return {
            "type": kind,
            "application_id": MJ_BOT_ID,
            "guild_id": self.guild_id,
            "channel_id": self.channel_id,
            "session_id": session_id,
            "nonce": nonce,
        }

    async def slash(
        self, session_id: str, nonce: str, name: str, options: list[dict], files: list[UploadedFile] = ()
    ) -> None:
        command = (await self.commands()).get(name)
        if command is None:
            command = (await self.commands(refresh=True))[name]
        payload = self._base(session_id, nonce, 2)
        payload["data"] = {
            "version": command["version"],
            "id": command["id"],
            "name": name,
            "type": 1,
            "options": options,
            "application_command": command,
            "attachments": [f.as_attachment() for f in files],
        }
        await self._request("POST", "/interactions", json=payload)

    async def button(self, session_id: str, nonce: str, message_id: str, custom_id: str, message_flags: int = 0) -> None:
        payload = self._base(session_id, nonce, 3)
        payload |= {"message_flags": message_flags, "message_id": message_id}
        payload["data"] = {"component_type": 2, "custom_id": custom_id}
        await self._request("POST", "/interactions", json=payload)

    async def modal_submit(self, session_id: str, nonce: str, modal_id: str, custom_id: str, values: dict[str, str]) -> None:
        payload = self._base(session_id, nonce, 5)
        payload["data"] = {
            "id": modal_id,
            "custom_id": custom_id,
            "components": [
                {"type": 1, "components": [{"type": 4, "custom_id": key, "value": value}]}
                for key, value in values.items()
            ],
        }
        await self._request("POST", "/interactions", json=payload)

    # --- files ---------------------------------------------------------------

    async def upload(self, files: list[tuple[str, bytes]]) -> list[UploadedFile]:
        response = await self._request(
            "POST",
            f"/channels/{self.channel_id}/attachments",
            json={"files": [{"filename": n, "file_size": len(b), "id": str(i)} for i, (n, b) in enumerate(files)]},
        )
        staged = []
        for i, ((name, data), slot) in enumerate(zip(files, response.json()["attachments"])):
            put = await self._http.put(slot["upload_url"], content=data, headers={"Content-Type": "application/octet-stream"})
            put.raise_for_status()
            staged.append(UploadedFile(i, name, slot["upload_filename"]))
        return staged

    async def post_image(self, filename: str, data: bytes, content: str = "igen asset") -> str:
        """Post an image as a normal channel message and return its CDN URL (for image prompts / sref)."""
        (staged,) = await self.upload([(filename, data)])
        response = await self._request(
            "POST",
            f"/channels/{self.channel_id}/messages",
            json={"content": content, "nonce": make_nonce(), "attachments": [staged.as_attachment()]},
        )
        return response.json()["attachments"][0]["url"]

    async def download(self, url: str) -> bytes:
        response = await self._http.get(url, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
        return response.content
