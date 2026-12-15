from src.config import settings
from tests import pg


def test_tests_never_use_the_configured_database():
    assert settings.database_url.partition("?")[0].endswith("_test")
    assert settings.database_url != pg.CONFIGURED_URL or pg.CONFIGURED_URL.partition("?")[0].endswith("_test")


def test_test_url_adds_the_suffix_once_and_keeps_the_query():
    assert pg.test_url("postgresql://u:p@h:5434/diablo") == "postgresql://u:p@h:5434/diablo_test"
    assert pg.test_url("postgresql://u:p@h/diablo_test") == "postgresql://u:p@h/diablo_test"
    assert pg.test_url("postgresql://u:p@h/diablo?sslmode=require") == "postgresql://u:p@h/diablo_test?sslmode=require"
