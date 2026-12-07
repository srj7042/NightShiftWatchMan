"""Bounded connection pool for the vulnerable orders-api sample service."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass


class PoolExhaustedError(RuntimeError):
    """Raised when no database connections are available in the pool."""


@dataclass
class DBConnection:
    conn_id: str
    in_use: bool = False

    def execute(self, query: str, params: tuple | None = None) -> dict:
        return {"conn_id": self.conn_id, "query": query, "params": params or (), "ok": True}


class ConnectionPool:
    """Thread-safe fixed-size connection pool."""

    def __init__(self, max_size: int = 5) -> None:
        self.max_size = max_size
        self._lock = threading.Lock()
        self._connections = [DBConnection(conn_id=f"conn-{i+1}") for i in range(max_size)]

    def acquire(self) -> DBConnection:
        with self._lock:
            for conn in self._connections:
                if not conn.in_use:
                    conn.in_use = True
                    return conn
        raise PoolExhaustedError(
            f"Connection pool exhausted: all {self.max_size} connections are in use"
        )

    def release(self, conn: DBConnection) -> None:
        with self._lock:
            conn.in_use = False

    def active_count(self) -> int:
        with self._lock:
            return sum(1 for c in self._connections if c.in_use)

    def reset(self) -> None:
        with self._lock:
            for conn in self._connections:
                conn.in_use = False


def new_order_id() -> str:
    return f"ord-{uuid.uuid4().hex[:8]}"
