"""One optional group reply, from the initial wait to the provider's final text."""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import aclosing

from .prompt import visible_text
from .trace import cost, reported_model


class PendingChime(asyncio.Event):
    """Set when the opportunity has passed. Only the current request is interrupted."""

    def __init__(self, target, prompt):
        super().__init__()
        self.reason = ""
        self.target = target
        self.prompt = prompt
        self.picture = None
        self.caption_pending = set()
        self.caption_ready = asyncio.Event()
        self.updates = deque(maxlen=8)
        self.judging = False
        self.distance = 0
        self.draft = ""
        self.complete = False
        self.tokens = 0
        self.model = ""

    def expect_caption(self, token):
        self.caption_pending.add(token)
        self.caption_ready.clear()

    def finish_caption(self, token):
        self.caption_pending.discard(token)
        if not self.caption_pending:
            self.caption_ready.set()

    async def wait_for_caption(self):
        if not self.caption_pending:
            return
        try:
            await asyncio.wait_for(self.run(self.caption_ready.wait()), 8)
        except asyncio.TimeoutError:
            pass

    async def run(self, request):
        """Stop a blocked provider even if its next chunk never arrives."""
        work = asyncio.create_task(request)
        stop = asyncio.create_task(self.wait())
        try:
            await asyncio.wait((work, stop), return_when=asyncio.FIRST_COMPLETED)
            if work.done():
                return work.result()
        finally:
            work.cancel()
            stop.cancel()
            await asyncio.gather(work, stop, return_exceptions=True)

    async def generate(self, context, pid, prompt, system, *, streaming=True):
        """Keep partial text for review. Only a final response is eligible for chat."""
        if self.is_set():
            return
        args = {"prompt": prompt, "system_prompt": system, "contexts": [], "persist": False}
        lookup = getattr(context, "get_provider_by_id", None)
        provider = lookup(pid) if streaming and callable(lookup) else None
        stream = getattr(provider, "text_chat_stream", None)
        if callable(stream):
            received = False
            pieces = []
            try:
                async with aclosing(stream(**args)) as replies:
                    async for part in replies:
                        received = True
                        # Usage on successive frames is cumulative.
                        self.tokens = cost(part) or self.tokens
                        self.model = reported_model(part) or self.model
                        if not part.is_chunk:
                            self.draft = visible_text(part.completion_text or "")
                            self.complete = True
                            return
                        if part.completion_text:
                            pieces.append(part.completion_text)
                        if self.is_set():
                            return
                raise RuntimeError("Draft stream ended without a final response")
            except NotImplementedError:
                # AstrBot's base provider defines a stream stub. Never repeat a
                # request after receiving any frame, even a textless one.
                if received:
                    raise
            finally:
                if not self.complete:
                    self.draft = visible_text("".join(pieces))

        if not self.is_set():
            result = await context.llm_generate(chat_provider_id=pid, **args)
            self.tokens = cost(result)
            self.model = reported_model(result)
            self.draft = visible_text(result.completion_text or "")
            self.complete = True
