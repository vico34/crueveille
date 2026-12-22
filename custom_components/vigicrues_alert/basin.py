"""Short-range precipitation and upstream monitoring."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import isfinite

from aiohttp import ClientError

from .api import Station, VigicruesApiClient, VigicruesApiError

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


@dataclass(frozen=True)
class Rain:
    total_mm: float
    peak_probability: float
    end: datetime


def parse_rain(payload: dict, now: datetime, hours: int) -> Rain:
    """Select complete hourly intervals ending after the current UTC hour."""
    hourly = payload["hourly"]
    start = now.replace(minute=0, second=0, microsecond=0)
    amounts = []
    probabilities = []
    for offset in range(1, hours + 1):
        end = start + timedelta(hours=offset)
        index = hourly["time"].index(end.strftime("%Y-%m-%dT%H:%M"))
        amount = float(hourly["precipitation"][index])
        probability = float(hourly["precipitation_probability"][index])
        if not isfinite(amount) or amount < 0 or not 0 <= probability <= 100:
            raise ValueError("Invalid hourly forecast")
        amounts.append(amount)
        probabilities.append(probability)
    return Rain(round(sum(amounts), 2), max(probabilities), end)


async def forecast(session, station: Station, hours: int) -> Rain | None:
    params = {
        "latitude": station.latitude,
        "longitude": station.longitude,
        "hourly": "precipitation,precipitation_probability",
        "forecast_hours": hours + 2,
        "timezone": "UTC",
    }
    try:
        async with session.get(FORECAST_URL, params=params, timeout=6) as response:
            response.raise_for_status()
            return parse_rain(await response.json(), datetime.now(UTC), hours)
    except (ClientError, TimeoutError, ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError):
        return None


async def upstream(client: VigicruesApiClient, codes: list[str], local: str) -> dict:
    """Limit simultaneous Hub'Eau calls and isolate unavailable stations."""
    limit = asyncio.Semaphore(3)

    async def read(code):
        try:
            async with limit, asyncio.timeout(5):
                return await client.observations(code, "H")
        except (VigicruesApiError, TimeoutError):
            return []

    selected = [code for code in codes if code != local.upper()]
    results = await asyncio.gather(*(read(code) for code in selected))
    return dict(zip(selected, results, strict=True))
