"""WebSocket fan-out. publish() is safe to call from sync (threadpool) code."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

log = logging.getLogger("mathub.realtime")


class Hub:
    def __init__(self) -> None:
        self.clients: set[Any] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    async def connect(self, ws) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws) -> None:
        self.clients.discard(ws)

    async def _broadcast(self, message: dict) -> None:
        text = json.dumps(message, default=str)
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_text(text)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    def publish(self, message: dict) -> None:
        if not self.clients or not self.loop or self.loop.is_closed():
            return
        try:
            asyncio.run_coroutine_threadsafe(self._broadcast(message), self.loop)
        except Exception:  # noqa: BLE001
            log.exception("realtime publish failed")


hub = Hub()


def publish(message: dict) -> None:
    hub.publish(message)
