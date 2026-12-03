"""The price providers configured with the owner's keys (a missing key means no such provider)."""

from pathlib import Path

import httpx

from myportfolio.config import Settings
from myportfolio.demo.fetch import DailyCloseSource
from myportfolio.providers.base import DailyBudget, RateLimiter
from myportfolio.providers.eodhd import FREE_PLAN_DAILY_CALLS, EodhdClient
from myportfolio.providers.nbp import NbpClient
from myportfolio.providers.symbols import PROVIDER_EODHD, PROVIDER_TWELVE_DATA
from myportfolio.providers.twelvedata import FREE_PLAN_INTERVAL_SECONDS, TwelveDataClient


def build_sources(settings: Settings, http: httpx.Client) -> dict[str, DailyCloseSource]:
    sources: dict[str, DailyCloseSource] = {}
    if settings.twelve_data_api_key is not None:
        sources[PROVIDER_TWELVE_DATA] = TwelveDataClient(
            settings.twelve_data_api_key.get_secret_value(),
            http,
            RateLimiter(FREE_PLAN_INTERVAL_SECONDS),
        )
    if settings.eodhd_api_key is not None:
        sources[PROVIDER_EODHD] = EodhdClient(
            settings.eodhd_api_key.get_secret_value(),
            http,
            # one call stays unused: the provider also bills failed calls we cannot see
            DailyBudget(
                Path(settings.data_dir) / "cache" / "eodhd_budget.json", FREE_PLAN_DAILY_CALLS - 1
            ),
        )
    return sources


def build_fx_source(http: httpx.Client) -> NbpClient:
    return NbpClient(http)
