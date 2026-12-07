"""Base class and typed contracts for bounded NightShiftWatchMan specialist agents."""

from __future__ import annotations

import asyncio
import time
from abc import ABC, abstractmethod
from typing import Generic, TypeVar

from pydantic import BaseModel

InputT = TypeVar("InputT", bound=BaseModel)
OutputT = TypeVar("OutputT", bound=BaseModel)


class ToolPermissionError(PermissionError):
    """Raised when an agent attempts to invoke a tool outside its allow-list."""


class AgentContext:
    """Execution context enforcing per-agent tool permissions."""

    def __init__(self, agent_name: str, allowed_tools: frozenset[str]) -> None:
        self.agent_name = agent_name
        self.allowed_tools = allowed_tools
        self.invoked_tools: list[str] = []

    def require_tool(self, tool_name: str) -> None:
        if tool_name not in self.allowed_tools:
            raise ToolPermissionError(
                f"Agent '{self.agent_name}' is not permitted to use tool '{tool_name}'"
            )
        self.invoked_tools.append(tool_name)


class BoundedAgent(ABC, Generic[InputT, OutputT]):
    """Base class for all bounded specialist agents with timeout, retry, and permission enforcement."""

    name: str = "base_agent"
    timeout_seconds: float = 15.0
    max_retries: int = 1
    allowed_tools: frozenset[str] = frozenset()

    @abstractmethod
    async def execute(self, payload: InputT, ctx: AgentContext) -> OutputT:
        """Execute the bounded agent logic."""

    async def run(self, payload: InputT) -> tuple[OutputT, dict]:
        last_exc: Exception | None = None
        start = time.perf_counter()
        for attempt in range(self.max_retries + 1):
            ctx = AgentContext(self.name, self.allowed_tools)
            try:
                result = await asyncio.wait_for(
                    self.execute(payload, ctx),
                    timeout=self.timeout_seconds,
                )
                duration_ms = int((time.perf_counter() - start) * 1000)
                meta = {
                    "duration_ms": duration_ms,
                    "retries": attempt,
                    "invoked_tools": ctx.invoked_tools,
                }
                return result, meta
            except Exception as exc:
                last_exc = exc
        raise RuntimeError(f"Agent '{self.name}' failed after {self.max_retries + 1} attempts: {last_exc}") from last_exc
