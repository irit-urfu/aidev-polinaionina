"""In-memory rate limiting по IP-адресу.

НФТ / безопасность: защита `POST /api/v1/admin/session` от перебора пароля
по частоте запросов (docs/architecture.md §6 STRIDE).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta

MAX_REQUESTS_PER_MINUTE = 10
WINDOW_SECONDS = 60
MAX_IPS = 10_000


@dataclass
class _Window:
    timestamps: deque[datetime] = field(default_factory=deque)
    last_seen: datetime | None = None


class RateLimiter:
    """Ограничивает число запросов с одного IP за скользящее окно.

    Экземпляры с одним `name` — синглтоны, чтобы сброс из тестов
    затрагивал тот же объект, который использует приложение.
    """

    _instances: dict[str, RateLimiter] = {}
    _initialized: set[str] = set()

    def __new__(cls, name: str = "default", *args: object, **kwargs: object) -> RateLimiter:
        if name not in cls._instances:
            cls._instances[name] = super().__new__(cls)
        return cls._instances[name]

    def __init__(
        self,
        name: str = "default",
        max_requests: int = MAX_REQUESTS_PER_MINUTE,
        window_seconds: int = WINDOW_SECONDS,
        max_ips: int = MAX_IPS,
    ) -> None:
        if name in self._initialized:
            return
        self.name = name
        self.max_requests = max_requests
        self.window = timedelta(seconds=window_seconds)
        self.max_ips = max_ips
        self._buckets: dict[str, _Window] = {}
        self._initialized.add(name)

    def is_allowed(self, client_ip: str, now: datetime) -> bool:
        """Вернуть True, если запрос с `client_ip` в пределах лимита."""
        self._cleanup(now)
        bucket = self._buckets.get(client_ip)
        if bucket is None:
            bucket = _Window()
            self._buckets[client_ip] = bucket
        if len(bucket.timestamps) < self.max_requests:
            bucket.timestamps.append(now)
            bucket.last_seen = now
            return True
        return False

    def clear(self) -> None:
        """Сбросить все счётчики (для тестов и перезапуска процесса)."""
        self._buckets.clear()

    def _cleanup(self, now: datetime) -> None:
        cutoff = now - self.window
        expired: list[str] = []
        for ip, bucket in self._buckets.items():
            while bucket.timestamps and bucket.timestamps[0] < cutoff:
                bucket.timestamps.popleft()
            if not bucket.timestamps:
                expired.append(ip)
            elif bucket.last_seen is not None and bucket.last_seen < cutoff:
                bucket.last_seen = bucket.timestamps[-1] if bucket.timestamps else None
        for ip in expired:
            del self._buckets[ip]
        if len(self._buckets) > self.max_ips:
            sorted_ips = sorted(
                self._buckets,
                key=lambda ip: self._buckets[ip].last_seen or datetime.min,
            )
            for ip in sorted_ips[: len(self._buckets) - self.max_ips]:
                del self._buckets[ip]
