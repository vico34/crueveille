"""Client for Hub'Eau Hydrometrie API."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import asin, cos, isfinite, radians, sin, sqrt
from typing import Any

from aiohttp import ClientError, ClientSession
from yarl import URL

from .const import HUBEAU_BASE_URL


class VigicruesApiError(Exception):
    """Raised when the Hub'Eau API request fails."""


@dataclass(frozen=True)
class Station:
    """Hydrometric station metadata."""

    code: str
    label: str
    latitude: float
    longitude: float
    distance_km: float | None = None


@dataclass(frozen=True)
class Observation:
    """Hydrometric observation."""

    value: float
    observed_at: datetime


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in kilometers."""
    earth_radius_km = 6371.0
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = (
        sin(dlat / 2) ** 2
        + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    )
    return 2 * earth_radius_km * asin(sqrt(a))


def _parse_datetime(value: str) -> datetime:
    observed_at = datetime.fromisoformat(value)
    if observed_at.tzinfo is None:
        raise ValueError("Observation timestamp has no timezone")
    return observed_at.astimezone(UTC)


class VigicruesApiClient:
    """Small async client for the Hydrometrie API."""

    def __init__(self, session: ClientSession) -> None:
        self._session = session

    async def _get_rows(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        url = URL(f"{HUBEAU_BASE_URL}/{path}")
        try:
            async with self._session.get(url, params=params, timeout=20) as response:
                if response.status >= 400:
                    text = await response.text()
                    raise VigicruesApiError(
                        f"Hub'Eau returned HTTP {response.status}: {text[:200]}"
                    )
                payload = await response.json()
        except (ClientError, TimeoutError, ValueError) as err:
            raise VigicruesApiError(f"Hub'Eau request failed for {path}") from err

        rows = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise VigicruesApiError(f"Hub'Eau returned invalid data for {path}")
        return rows

    async def get_station(self, station_code: str) -> Station:
        """Return metadata for one station."""
        rows = await self._get_rows(
            "referentiel/stations",
            {
                "code_station": station_code,
                "format": "json",
                "size": 1,
                "fields": ",".join(
                    [
                        "code_station",
                        "libelle_station",
                        "latitude_station",
                        "longitude_station",
                    ]
                ),
            },
        )
        if not rows:
            raise VigicruesApiError(f"Station {station_code} introuvable")
        return _station_from_row(rows[0])

    async def find_nearest_station(
        self,
        latitude: float,
        longitude: float,
        radius_km: float,
    ) -> Station:
        """Find the nearest station around a location."""
        lat_delta = radius_km / 111.0
        lon_delta = radius_km / max(1.0, 111.0 * cos(radians(latitude)))
        rows = await self._get_rows(
            "referentiel/stations",
            {
                "bbox": ",".join(
                    str(value)
                    for value in (
                        longitude - lon_delta,
                        latitude - lat_delta,
                        longitude + lon_delta,
                        latitude + lat_delta,
                    )
                ),
                "format": "json",
                "size": 200,
                "fields": ",".join(
                    [
                        "code_station",
                        "libelle_station",
                        "latitude_station",
                        "longitude_station",
                    ]
                ),
            },
        )
        stations = [
            _station_from_row(row, latitude, longitude)
            for row in rows
            if row.get("latitude_station") is not None
            and row.get("longitude_station") is not None
        ]
        stations = [
            station
            for station in stations
            if station.distance_km is not None and station.distance_km <= radius_km
        ]
        if not stations:
            raise VigicruesApiError("Aucune station hydrometrique trouvee dans le rayon")
        return min(stations, key=lambda station: station.distance_km)

    async def observations(
        self,
        station_code: str,
        grandeur: str,
        history_hours: int = 6,
        size: int = 80,
    ) -> list[Observation]:
        """Return recent observations for a station and hydrometric value."""
        start = datetime.now(UTC) - timedelta(hours=history_hours)
        rows = await self._get_rows(
            "observations_tr",
            {
                "code_entite": station_code,
                "grandeur_hydro": grandeur,
                "date_debut_obs": start.isoformat().replace("+00:00", "Z"),
                "sort": "desc",
                "format": "json",
                "size": size,
                "fields": "date_obs,resultat_obs",
            },
        )
        observations: list[Observation] = []
        for row in rows:
            if row.get("resultat_obs") is None or row.get("date_obs") is None:
                continue
            try:
                value = float(row["resultat_obs"])
                observed_at = _parse_datetime(row["date_obs"])
                if not isfinite(value):
                    raise ValueError("Non-finite observation")
            except (TypeError, ValueError, OverflowError) as err:
                raise VigicruesApiError(
                    f"Hub'Eau returned an invalid {grandeur} observation for {station_code}"
                ) from err
            observations.append(Observation(value=value, observed_at=observed_at))
        return sorted(observations, key=lambda obs: obs.observed_at, reverse=True)


def _station_from_row(
    row: dict[str, Any],
    latitude: float | None = None,
    longitude: float | None = None,
) -> Station:
    try:
        code = row["code_station"]
        station_latitude = float(row["latitude_station"])
        station_longitude = float(row["longitude_station"])
        if not isinstance(code, str) or not code:
            raise ValueError("Missing station code")
        if not (-90 <= station_latitude <= 90 and -180 <= station_longitude <= 180):
            raise ValueError("Invalid station coordinates")
    except (KeyError, TypeError, ValueError, OverflowError) as err:
        raise VigicruesApiError("Hub'Eau returned invalid station metadata") from err
    station_distance = None
    if latitude is not None and longitude is not None:
        station_distance = distance_km(
            latitude,
            longitude,
            station_latitude,
            station_longitude,
        )
    return Station(
        code=code,
        label=row.get("libelle_station") or code,
        latitude=station_latitude,
        longitude=station_longitude,
        distance_km=station_distance,
    )
