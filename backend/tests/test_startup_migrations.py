"""A failed migration stops the app in production and is only a warning everywhere else."""

import asyncio
import logging

import pytest
from main import apply_migrations, is_production

from src.db import migrate


def _failing(monkeypatch):
    async def boom(pool):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(migrate, "run_migrations", boom)


def test_production_is_only_the_exact_setting(monkeypatch):
    monkeypatch.delenv("DIABLO_ENV", raising=False)
    assert not is_production()
    monkeypatch.setenv("DIABLO_ENV", "dev")
    assert not is_production()
    monkeypatch.setenv("DIABLO_ENV", "Production")
    assert is_production()


def test_a_failed_migration_stops_the_app_in_production(monkeypatch):
    _failing(monkeypatch)
    monkeypatch.setenv("DIABLO_ENV", "production")
    with pytest.raises(RuntimeError, match="connection refused"):
        asyncio.run(apply_migrations(object()))


def test_a_failed_migration_is_a_warning_outside_production(monkeypatch, caplog):
    _failing(monkeypatch)
    monkeypatch.delenv("DIABLO_ENV", raising=False)
    with caplog.at_level(logging.WARNING):
        asyncio.run(apply_migrations(object()))
    assert "could not run migrations" in caplog.text


def test_working_migrations_pass_in_production(monkeypatch):
    calls = []

    async def fine(pool):
        calls.append(pool)
        return []

    monkeypatch.setattr(migrate, "run_migrations", fine)
    monkeypatch.setenv("DIABLO_ENV", "production")
    asyncio.run(apply_migrations("the pool"))
    assert calls == ["the pool"]
