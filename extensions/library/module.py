"""Starboard access to the same in-memory library used by the tavern."""

import asyncio
from pathlib import Path

from .tavern import Tavern


class Extension(Tavern):
    def __init__(self, plugin):
        super().__init__(plugin.context, plugin.cfg, plugin.data_dir)

    def permitted(self, username):
        readers = self.cfg.get("tavern_readers", [])
        return bool(
            isinstance(username, str)
            and username
            and not username.startswith("api_key:")
            and isinstance(readers, list)
            and username in readers
        )

    async def panel(self, username, body):
        if not self.permitted(username):
            return {"ok": False, "error": "无权查看禁书库"}
        if body.get("guide") is True:
            page = Path(__file__).with_name("guide.html")
            return {"ok": True, "guide": await asyncio.to_thread(page.read_text, encoding="utf-8")}
        query = body.get("query", "")
        if not isinstance(query, str) or len(query) > 160:
            return {"ok": False, "error": "场景限 160 字"}
        index = await self.library()
        query = query.strip()
        return {
            "ok": True,
            "books": index.books,
            "passages": len(index.passages),
            "dialogue": len(index.dialogue),
            "skipped": index.skipped,
            "sample": index.references(query, query) if query else "",
        }
