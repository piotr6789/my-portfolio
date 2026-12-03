"""Hermetic tests: they never read the developer's .env or API keys from the environment."""

import pytest

from myportfolio.config import Settings

KEY_VARIABLES = (
    "TWELVE_DATA_API_KEY",
    "EODHD_API_KEY",
    "MYPORTFOLIO_TWELVE_DATA_API_KEY",
    "MYPORTFOLIO_EODHD_API_KEY",
)


@pytest.fixture(autouse=True)
def hermetic_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in KEY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("MYPORTFOLIO_AUTO_REFRESH", "false")  # no background network in tests
