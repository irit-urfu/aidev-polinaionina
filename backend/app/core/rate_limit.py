"""In-memory rate limiting по IP-адресу.

НФТ / безопасность: защита `POST /api/v1/admin/session` от перебора пароля
по частоте запросов (docs/architecture.md §6 STRIDE).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

MAX_REQUESTS_PER_MINUTE = 10
WINDOW_SECONDS = 60
MAX_IPS = 10_000


@dataclass
class _Window:
    start: datetime
    count: int = 0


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
        if bucket is None or now - bucket.start >= self.window:
            self._buckets[client_ip] = _Window(start=now, count=1)
            return True
        if bucket.count < self.max_requests:
            bucket.count += 1
            return True
        return False

    def clear(self) -> None:
        """Сбросить все счётчики (для тестов и перезапуска процесса)."""
        self._buckets.clear()

    def _cleanup(self, now: datetime) -> None:
        cutoff = now - self.window
        expired = [ip for ip, bucket in self._buckets.items() if bucket.start < cutoff]
        for ip in expired:
            del self._buckets[ip]
        if len(self._buckets) > self.max_ips:
            sorted_ips = sorted(self._buckets, key=lambda ip: self._buckets[ip].start)
            for ip in sorted_ips[: len(self._buckets) - self.max_ips]:
                del self._buckets[ip]
