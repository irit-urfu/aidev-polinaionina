"""Общие фикстуры тестов.

Правила из `docs/testing.md` §1:
- часы фиксированы (`now = 2026-11-27T10:00:00+05:00`);
- база — реальная PostgreSQL 16, схема из `docs/data-model.md`;
- каждый тест выполняется в транзакции и откатывается;
- API проверяется через `TestClient`.

Наборы данных A, Д, В, П — из `docs/testing.md` §2. Значения не выдумываются.
"""

import os
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime

import pytest
from app.core.clock import get_now
from app.core.rate_limit import RateLimiter
from app.core.security import hash_password
from app.db.models import (
    AdminUser,
    Agency,
    Base,
    City,
    Country,
    Excursion,
    ExcursionDate,
    ExcursionPlace,
    Photo,
    Place,
    Review,
)
from app.db.session import get_session
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session

FIXED_NOW = datetime(2026, 11, 27, 5, 0, tzinfo=UTC)

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://tropa@localhost:5433/tropa_test",
)


def utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    """Момент времени в UTC для тестовых данных."""
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    """Создать тестовую БД при первом запуске и накатить схему моделей."""
    url = make_url(TEST_DATABASE_URL)
    admin_engine = create_engine(url.set(database="tropa"), isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as connection:
        exists = connection.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :name"),
            {"name": url.database},
        ).scalar()
        if not exists:
            connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin_engine.dispose()

    engine = create_engine(TEST_DATABASE_URL, future=True)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def db_session(engine: Engine) -> Iterator[Session]:
    """Сессия в транзакции, которая откатывается после теста."""
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            transaction.rollback()


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    """Сбросить in-memory rate limiting перед каждым тестом."""
    RateLimiter(name="admin_login").clear()


@pytest.fixture()
def client(db_session: Session) -> Iterator[TestClient]:
    """Клиент API с подменой сессии и фиксированных часов."""
    app = create_app()
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_now] = lambda: FIXED_NOW
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def make_admin_user(
    session: Session,
    *,
    email: str = "admin@excursions-demo.ru",
    password: str | None = None,
    password_hash: str | None = None,
    failed_attempts: int = 0,
    locked_until: datetime | None = None,
) -> AdminUser:
    """Создать тестового администратора.

    Передайте либо `password` (будет захэширован), либо `password_hash`.
    """
    if password_hash is None:
        password_hash = hash_password(password or "SecurePass123!")
    user = AdminUser(
        email=email,
        password_hash=password_hash,
        failed_attempts=failed_attempts,
        locked_until=locked_until,
    )
    session.add(user)
    session.flush()
    return user


@pytest.fixture()
def admin_user(db_session: Session) -> AdminUser:
    """Тестовый администратор с паролем SecurePass123!."""
    return make_admin_user(db_session, password="SecurePass123!")


def make_excursion(
    session: Session,
    *,
    agency_id: int,
    place_ids: Sequence[int],
    title: str,
    price_rub: int,
    duration_hours: int,
    has_meal: bool,
    status: str,
    starts_at: Sequence[datetime],
    scores: Sequence[int] = (),
    with_photo: bool = True,
) -> Excursion:
    """Создать экскурсию с местами, датами, фото и оценками."""
    excursion = Excursion(
        agency_id=agency_id,
        title=title,
        description="Что включено и что оплачивается отдельно: …",
        price_rub=price_rub,
        duration_hours=duration_hours,
        has_meal=has_meal,
        status=status,
        created_at=FIXED_NOW,
        updated_at=FIXED_NOW,
        published_at=FIXED_NOW if status == "published" else None,
    )
    session.add(excursion)
    session.flush()

    for position, place_id in enumerate(place_ids, start=1):
        session.add(
            ExcursionPlace(excursion_id=excursion.id, place_id=place_id, position=position)
        )
    for starts in starts_at:
        session.add(ExcursionDate(excursion_id=excursion.id, starts_at=starts))
    if with_photo:
        session.add(
            Photo(
                excursion_id=excursion.id,
                url=f"https://storage.example/excursions/{excursion.id}/cover.jpg",
                alt=title,
                position=1,
            )
        )
    for score in scores:
        session.add(
            Review(
                excursion_id=excursion.id,
                score=score,
                text=None,
                is_demo=True,
                created_at=FIXED_NOW,
            )
        )
    session.flush()
    return excursion


@pytest.fixture()
def geo(db_session: Session) -> dict[str, int]:
    """Справочники из `docs/testing.md` §2.1."""
    country = Country(name="Россия")
    db_session.add(country)
    db_session.flush()

    city = City(country_id=country.id, name="Екатеринбург", timezone="Asia/Yekaterinburg")
    db_session.add(city)
    db_session.flush()

    places = [
        Place(city_id=city.id, name="Озеро Шарташ"),
        Place(city_id=city.id, name="Исторический центр Екатеринбурга"),
        Place(city_id=city.id, name="Граница Европы и Азии"),
    ]
    agencies = [
        Agency(
            name="Уральские маршруты",
            phone="+7 (900) 000-11-22",
            email="info@ural-demo.ru",
            website="https://ural-demo.ru",
        ),
        Agency(
            name="Городские истории",
            phone="+7 (900) 000-33-44",
            email="hello@city-demo.ru",
            website="https://city-demo.ru",
        ),
    ]
    db_session.add_all([*places, *agencies])
    db_session.flush()

    return {
        "country_id": country.id,
        "city_id": city.id,
        "place1": places[0].id,
        "place2": places[1].id,
        "place3": places[2].id,
        "agency1": agencies[0].id,
        "agency2": agencies[1].id,
    }


@pytest.fixture()
def dataset_a(db_session: Session, geo: dict[str, int]) -> dict[str, int]:
    """Набор А «design.md 2.5» — `docs/testing.md` §2.2."""
    a1 = make_excursion(
        db_session,
        agency_id=geo["agency1"],
        place_ids=[geo["place1"]],
        title="Прогулка вокруг Шарташа",
        price_rub=1500,
        duration_hours=2,
        has_meal=False,
        status="published",
        starts_at=[utc(2026, 12, 5, 5)],
        scores=[5] * 12 + [4] * 12,
    )
    a2 = make_excursion(
        db_session,
        agency_id=geo["agency2"],
        place_ids=[geo["place2"]],
        title="Знакомство с Екатеринбургом",
        price_rub=2000,
        duration_hours=3,
        has_meal=True,
        status="published",
        starts_at=[utc(2026, 12, 6, 6)],
        scores=[5] * 3 + [4] * 15,
    )
    a3 = make_excursion(
        db_session,
        agency_id=geo["agency1"],
        place_ids=[geo["place3"]],
        title="Путешествие к границе Европы и Азии",
        price_rub=2800,
        duration_hours=4,
        has_meal=False,
        status="published",
        starts_at=[utc(2026, 12, 12, 4, 30)],
    )
    a4 = make_excursion(
        db_session,
        agency_id=geo["agency2"],
        place_ids=[geo["place2"]],
        title="Вечерний Екатеринбург",
        price_rub=1900,
        duration_hours=2,
        has_meal=False,
        status="published",
        starts_at=[utc(2026, 12, 13, 13)],
        scores=[4] * 5 + [5] * 4,
    )
    a5 = make_excursion(
        db_session,
        agency_id=geo["agency1"],
        place_ids=[geo["place1"]],
        title="Тестовая экскурсия",
        price_rub=1700,
        duration_hours=2,
        has_meal=False,
        status="draft",
        starts_at=[utc(2026, 12, 5, 7)],
        with_photo=False,
    )
    return {"A1": a1.id, "A2": a2.id, "A3": a3.id, "A4": a4.id, "A5": a5.id}


@pytest.fixture()
def dataset_d(db_session: Session, geo: dict[str, int]) -> dict[str, int]:
    """Набор Д «границы дат и статусов» — `docs/testing.md` §2.3."""
    common = {
        "agency_id": geo["agency1"],
        "duration_hours": 2,
        "has_meal": False,
        "scores": (),
    }
    d1 = make_excursion(
        db_session, place_ids=[geo["place1"]], title="D1", price_rub=1600,
        status="published", starts_at=[utc(2026, 12, 4, 20)], **common,
    )
    d2 = make_excursion(
        db_session, place_ids=[geo["place1"]], title="D2", price_rub=1650,
        status="published", starts_at=[utc(2026, 12, 5, 20)], **common,
    )
    d3 = make_excursion(
        db_session, place_ids=[geo["place1"]], title="D3", price_rub=1700,
        status="published", starts_at=[utc(2026, 11, 27, 4)], **common,
    )
    d4 = make_excursion(
        db_session, place_ids=[geo["place1"]], title="D4", price_rub=1750,
        status="published", starts_at=[utc(2026, 11, 27, 7)], **common,
    )
    d5 = make_excursion(
        db_session, place_ids=[geo["place1"]], title="D5", price_rub=1800,
        status="published",
        starts_at=[utc(2026, 11, 26, 5), utc(2026, 12, 20, 5)],
        **common,
    )
    d6 = make_excursion(
        db_session, place_ids=[geo["place1"]], title="D6", price_rub=1850,
        status="draft", starts_at=[utc(2026, 12, 5, 7)], **common,
    )
    d7 = make_excursion(
        db_session, place_ids=[geo["place2"]], title="D7", price_rub=1900,
        status="published", starts_at=[utc(2026, 12, 5, 7)], **common,
    )
    return {
        "D1": d1.id, "D2": d2.id, "D3": d3.id, "D4": d4.id,
        "D5": d5.id, "D6": d6.id, "D7": d7.id,
    }


@pytest.fixture()
def dataset_v(db_session: Session, geo: dict[str, int]) -> dict[str, int]:
    """Набор В «сортировка и равенства» — `docs/testing.md` §2.4."""
    common = {
        "agency_id": geo["agency1"],
        "place_ids": [geo["place1"]],
        "duration_hours": 2,
        "has_meal": False,
        "status": "published",
    }
    s1 = make_excursion(
        db_session, title="Альфа", price_rub=1500, starts_at=[utc(2026, 12, 5, 5)],
        scores=[5, 4], **common,
    )
    s2 = make_excursion(
        db_session, title="Бета", price_rub=2000, starts_at=[utc(2026, 12, 6, 6)],
        scores=[4, 4], **common,
    )
    s3 = make_excursion(
        db_session, title="Гамма", price_rub=2800, starts_at=[utc(2026, 12, 12, 4, 30)],
        **common,
    )
    s4 = make_excursion(
        db_session, title="Вечерняя", price_rub=1900, starts_at=[utc(2026, 12, 13, 13)],
        scores=[4, 4], **common,
    )
    s5 = make_excursion(
        db_session, title="Бета", price_rub=2000, starts_at=[utc(2026, 12, 6, 6)],
        scores=[4, 4], **common,
    )
    return {"S1": s1.id, "S2": s2.id, "S3": s3.id, "S4": s4.id, "S5": s5.id}


@pytest.fixture()
def dataset_p(db_session: Session, geo: dict[str, int]) -> dict[str, int]:
    """Набор П «пагинация»: 21 экскурсия — `docs/testing.md` §2.5."""
    created: dict[str, int] = {}
    for number in range(1, 22):
        excursion = make_excursion(
            db_session,
            agency_id=geo["agency1"],
            place_ids=[geo["place1"]],
            title=f"Пагинация {number:02d}",
            price_rub=1000 + number,
            duration_hours=2,
            has_meal=False,
            status="published",
            starts_at=[utc(2027, 1, 10, 5)],
        )
        created[f"P{number:02d}"] = excursion.id
    return created
