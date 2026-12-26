"""API-тесты админ-сессии (T-006).

Тесты написаны до реализации; первый прогон должен упасть
из-за отсутствия эндпоинтов/поведения, а не из-за ошибок фикстур.
"""

import re
from datetime import UTC, datetime, timedelta

import pytest
from app.core.clock import get_now
from app.db.session import get_session
from app.main import create_app
from fastapi.testclient import TestClient

FIXED_NOW = datetime(2026, 11, 27, 5, 0, tzinfo=UTC)
EMAIL = "admin@excursions-demo.ru"
PASSWORD = "SecurePass123!"


def _client(db_session, now: datetime) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_now] = lambda: now
    return TestClient(app)


def _session_cookie(response) -> str:
    match = re.search(r"tropa_session=([^;]+)", response.headers["set-cookie"])
    assert match
    return match.group(1)


def test_login_success(admin_user, db_session):
    """TC-A01: успешный вход устанавливает cookie."""
    client = _client(db_session, FIXED_NOW)
    resp = client.post("/api/v1/admin/session", json={"email": EMAIL, "password": PASSWORD})

    assert resp.status_code == 200
    assert resp.json() == {"email": EMAIL}
    cookie = resp.headers["set-cookie"]
    assert "tropa_session=" in cookie
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "samesite=lax" in cookie.lower()
    assert "Path=/" in cookie


def test_check_session_success(admin_user, db_session):
    """TC-A02: GET /admin/session с действующей сессией."""
    c1 = _client(db_session, FIXED_NOW)
    login = c1.post("/api/v1/admin/session", json={"email": EMAIL, "password": PASSWORD})
    cookie = _session_cookie(login)

    c2 = _client(db_session, FIXED_NOW)
    c2.headers["Cookie"] = f"tropa_session={cookie}"
    resp = c2.get("/api/v1/admin/session")

    assert resp.status_code == 200
    assert resp.json()["email"] == EMAIL


def test_logout(admin_user, db_session):
    """TC-A03: выход удаляет сессию и инвалидирует cookie."""
    c1 = _client(db_session, FIXED_NOW)
    login = c1.post("/api/v1/admin/session", json={"email": EMAIL, "password": PASSWORD})
    cookie = _session_cookie(login)

    c2 = _client(db_session, FIXED_NOW)
    c2.headers["Cookie"] = f"tropa_session={cookie}"
    resp = c2.delete("/api/v1/admin/session")

    assert resp.status_code == 204
    set_cookie = resp.headers["set-cookie"]
    assert "tropa_session=" in set_cookie
    assert "Max-Age=0" in set_cookie or "Expires=" in set_cookie

    c3 = _client(db_session, FIXED_NOW)
    c3.headers["Cookie"] = f"tropa_session={cookie}"
    assert c3.get("/api/v1/admin/session").status_code == 401


def test_session_expires_after_inactivity(admin_user, db_session):
    """TC-A04: сессия истекает через 30 минут бездействия."""
    c1 = _client(db_session, FIXED_NOW)
    login = c1.post("/api/v1/admin/session", json={"email": EMAIL, "password": PASSWORD})
    cookie = _session_cookie(login)

    c2 = _client(db_session, FIXED_NOW + timedelta(minutes=20))
    c2.headers["Cookie"] = f"tropa_session={cookie}"
    assert c2.get("/api/v1/admin/session").status_code == 200

    c3 = _client(db_session, FIXED_NOW + timedelta(minutes=40))
    c3.headers["Cookie"] = f"tropa_session={cookie}"
    assert c3.get("/api/v1/admin/session").status_code == 200

    c4 = _client(db_session, FIXED_NOW + timedelta(minutes=71))
    c4.headers["Cookie"] = f"tropa_session={cookie}"
    resp = c4.get("/api/v1/admin/session")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthorized"


def test_five_failed_attempts_lock(admin_user, db_session):
    """TC-A06: 5 неверных паролей → 6-й запрос заблокирован."""
    client = _client(db_session, FIXED_NOW)
    for _ in range(5):
        resp = client.post("/api/v1/admin/session", json={"email": EMAIL, "password": "wrong"})
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "invalid_credentials"

    resp = client.post("/api/v1/admin/session", json={"email": EMAIL, "password": "wrong"})
    assert resp.status_code == 423
    assert resp.json()["error"]["code"] == "locked"
    assert "15 минут" in resp.json()["error"]["message"]


def test_locked_cannot_login_with_correct_password(admin_user, db_session):
    """TC-A07: заблокированный вход не пускает даже с верным паролем."""
    client = _client(db_session, FIXED_NOW)
    for _ in range(5):
        client.post("/api/v1/admin/session", json={"email": EMAIL, "password": "wrong"})

    resp = client.post("/api/v1/admin/session", json={"email": EMAIL, "password": PASSWORD})
    assert resp.status_code == 423


def test_lock_expires_and_resets(admin_user, db_session):
    """TC-A08: после 15 минут блокировка снимается и счётчик сбрасывается."""
    client = _client(db_session, FIXED_NOW)
    for _ in range(5):
        client.post("/api/v1/admin/session", json={"email": EMAIL, "password": "wrong"})

    client2 = _client(db_session, FIXED_NOW + timedelta(minutes=15))
    resp = client2.post("/api/v1/admin/session", json={"email": EMAIL, "password": PASSWORD})
    assert resp.status_code == 200


def test_login_validation_empty_email(db_session):
    """TC-A15: пустой email → 400."""
    client = _client(db_session, FIXED_NOW)
    resp = client.post("/api/v1/admin/session", json={"email": "", "password": PASSWORD})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "validation_failed"
    assert any(f["field"] == "email" for f in resp.json()["error"]["fields"])


def test_login_validation_empty_password(db_session):
    """TC-A15: пустой пароль → 400."""
    client = _client(db_session, FIXED_NOW)
    resp = client.post("/api/v1/admin/session", json={"email": EMAIL, "password": ""})
    assert resp.status_code == 400
    assert any(f["field"] == "password" for f in resp.json()["error"]["fields"])


def test_login_unknown_email(db_session):
    """TC-A16: несуществующий email → 401 invalid_credentials."""
    client = _client(db_session, FIXED_NOW)
    resp = client.post(
        "/api/v1/admin/session",
        json={"email": "missing@demo.ru", "password": PASSWORD},
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "invalid_credentials"


def test_rate_limit_blocks_after_ten_requests_per_minute(db_session):
    """TC-A17: более 10 запросов входа в минуту с одного IP → 429 rate_limited."""
    client = _client(db_session, FIXED_NOW)
    for _ in range(10):
        resp = client.post(
            "/api/v1/admin/session",
            json={"email": "missing@demo.ru", "password": "wrong"},
        )
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "invalid_credentials"

    resp = client.post(
        "/api/v1/admin/session",
        json={"email": "missing@demo.ru", "password": "wrong"},
    )
    assert resp.status_code == 429
    assert resp.json()["error"]["code"] == "rate_limited"
    assert "Слишком много попыток входа" in resp.json()["error"]["message"]


@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/api/v1/admin/excursions"),
        ("POST", "/api/v1/admin/agencies"),
        ("GET", "/api/v1/admin/audit"),
    ],
)
def test_admin_routes_require_session(method, path, db_session):
    """TC-A10: временные заглушки /admin/* требуют сессию."""
    client = _client(db_session, FIXED_NOW)
    resp = client.request(method, path)
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthorized"


def test_password_not_in_response(admin_user, db_session):
    """TC-A12: пароль/хэш не возвращаются в ответах."""
    client = _client(db_session, FIXED_NOW)
    resp = client.post("/api/v1/admin/session", json={"email": EMAIL, "password": PASSWORD})
    body = resp.text
    assert "password" not in body
    assert "SecurePass123!" not in body
