"""Единый формат ошибок `api.md` §0.

Формат ответа:

    {"error": {"code": "validation_failed", "message": "Проверьте параметры",
               "fields": [{"field": "price_from", "message": "..."}]}}

Тексты ошибок берутся из `docs/api.md` §0 и §2, новые не придумываются.
"""

from collections.abc import Sequence
from dataclasses import dataclass

GENERIC_MESSAGE = "Проверьте параметры"
INTERNAL_MESSAGE = "Внутренняя ошибка сервера"


@dataclass(frozen=True)
class FieldError:
    """Ошибка одного поля запроса."""

    field: str
    message: str


class ApiError(Exception):
    """Ошибка API, которую обработчик превращает в JSON формата `api.md` §0."""

    status_code: int = 400
    code: str = "validation_failed"
    message: str = GENERIC_MESSAGE

    def __init__(self, fields: Sequence[FieldError] | None = None) -> None:
        super().__init__(self.message)
        self.fields: list[FieldError] = list(fields or [])

    def to_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "message": self.message,
            "fields": [{"field": item.field, "message": item.message} for item in self.fields],
        }


class DomainValidationError(ApiError):
    """Нарушено правило ФТ: ответ 400 `validation_failed`.

    Намеренно не наследует `ValueError`, чтобы Pydantic не заворачивал ошибку
    в собственный `ValidationError` и текст поля оставался нашим.
    """


class InvalidCredentialsError(ApiError):
    """Неверный email или пароль (api.md §6.6)."""

    status_code: int = 401
    code: str = "invalid_credentials"
    message: str = "Неверный email или пароль"


class UnauthorizedError(ApiError):
    """Сессия отсутствует или истекла (api.md §6.6)."""

    status_code: int = 401
    code: str = "unauthorized"
    message: str = "Сессия завершена. Войдите снова"


class LockedError(ApiError):
    """Вход заблокирован после 5 неверных попыток (api.md §6.6)."""

    status_code: int = 423
    code: str = "locked"
    message: str = "Вход заблокирован на 15 минут"


class NotFoundError(ApiError):
    """Объект не найден (api.md §0)."""

    status_code: int = 404
    code: str = "not_found"
    message: str = "Объект не найден"


class PublicationBlockedError(ApiError):
    """Публикация невозможна: не заполнены обязательные поля (api.md §0, §7)."""

    status_code: int = 409
    code: str = "publication_blocked"
    message: str = "Публикация невозможна: заполните обязательные поля"


class RateLimitedError(ApiError):
    """Слишком много запросов (api.md §0, §6.2)."""

    status_code: int = 429
    code: str = "rate_limited"
    message: str = "Слишком много попыток входа, попробуйте позже"
