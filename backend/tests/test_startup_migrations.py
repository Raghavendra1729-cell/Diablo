"""A failed migration stops the app in production and is only a warning everywhere else."""

import asyncio
import logging

import pytest
from main import apply_migrations

from src.config import Settings, settings
from src.db import migrate


def _failing(monkeypatch):
    async def boom(pool):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(migrate, "run_migrations", boom)


@pytest.mark.parametrize("value,production", [("", False), ("dev", False), ("Production", True), ("production", True)])
def test_production_is_only_the_exact_setting(monkeypatch, value, production):
    monkeypatch.setenv("DIABLO_ENV", value)
    assert Settings.__dataclass_fields__["production"].default_factory() is production


def test_a_failed_migration_stops_the_app_in_production(monkeypatch):
    _failing(monkeypatch)
    monkeypatch.setattr(settings, "production", True)
    with pytest.raises(RuntimeError, match="connection refused"):
        asyncio.run(apply_migrations(object()))


def test_a_failed_migration_is_a_warning_outside_production(monkeypatch, caplog):
    _failing(monkeypatch)
    monkeypatch.setattr(settings, "production", False)
    with caplog.at_level(logging.WARNING):
        asyncio.run(apply_migrations(object()))
    assert "could not run migrations" in caplog.text


def test_working_migrations_pass_in_production(monkeypatch):
    calls = []

    async def fine(pool):
        calls.append(pool)
        return []

    monkeypatch.setattr(migrate, "run_migrations", fine)
    monkeypatch.setattr(settings, "production", True)
    asyncio.run(apply_migrations("the pool"))
    assert calls == ["the pool"]
