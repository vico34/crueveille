"""Data coordinator for Vigicrues Alert."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
import logging
from statistics import mean

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import Observation, Station, VigicruesApiClient, VigicruesApiError
from .network import candidates, discover, observed_delay
from .basin import Rain, forecast, upstream
from .const import (
    CONF_CRITICAL_HEIGHT_M,
    CONF_CRITICAL_RISE_CM_H,
    CONF_FORECAST_HOURS,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_RADIUS_KM,
    CONF_STATION_CODE,
    CONF_WARNING_HEIGHT_M,
    CONF_WARNING_RISE_CM_H,
    DEFAULT_CRITICAL_RISE_CM_H,
    DEFAULT_FORECAST_HOURS,
    DEFAULT_RADIUS_KM,
    DEFAULT_WARNING_RISE_CM_H,
    DOMAIN,
    RISK_CLEAR,
    RISK_CRITICAL,
    RISK_WATCH,
    RISK_WARNING,
    SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class VigicruesAlertData:
    """Current station data and computed risk."""

    station: Station
    water_level_m: float | None
    flow_m3_s: float | None
    height_observed_at: datetime | None
    flow_observed_at: datetime | None
    rise_cm_h: float | None
    forecast_height_m: float | None
    risk_level: str
    alert_reason: str
    rain: Rain | None = None
    upstream_rate: float | None = None
    upstream_details: dict = field(default_factory=dict)
    basin_watch: str | None = None
    official: dict = field(default_factory=dict)
    suggestions: list = field(default_factory=list)
    wet_context: bool | None = None
    saturation: float | None = None


class VigicruesAlertCoordinator(DataUpdateCoordinator[VigicruesAlertData]):
    """Fetch data from Hub'Eau and compute local alert state."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            logger=_LOGGER,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
            config_entry=entry,
        )
        self._session = async_get_clientsession(hass)
        self._client = VigicruesApiClient(self._session)
        self._station: Station | None = None
        self._network = {}
        self._locations = {}
        self._suggestions = None

    async def _async_update_data(self) -> VigicruesAlertData:
        try:
            station = await self._async_station()
            settings = self.config_entry.data
            hours = int(settings.get(CONF_FORECAST_HOURS, DEFAULT_FORECAST_HOURS))
            codes = settings.get("upstream_codes", "").replace(",", " ").split()
            weather = settings.get("weather_enabled", True)
            height, flow, readings, rain, official = await asyncio.gather(
                self._client.observations(station.code, "H"),
                self._optional_flow(station.code),
                upstream(self._client, codes, station.code),
                self._rain(station, hours, weather),
                self._network_data(station, codes),
            )
            data = self._build_data(station, height, flow)
            data = self._with_basin(data, readings, rain, weather, height)
            return replace(data, official=official, suggestions=self._suggestions or [])
        except VigicruesApiError as err:
            raise UpdateFailed(str(err)) from err
        except (KeyError, TypeError, ValueError) as err:
            raise ConfigEntryError(f"Configuration Vigicrues invalide: {err}") from err

    async def _network_data(self, station, codes):
        official = {}
        try:
            async with asyncio.timeout(12):
                official = await discover(self._session, station, self._network)
                if self._suggestions is None:
                    lat, lon = station.latitude, station.longitude
                    rows = await self._client._get_rows("referentiel/stations", {
                        "bbox": f"{lon-0.6},{lat-0.4},{lon+0.6},{lat+0.4}",
                        "size": 1000,
                        "fields": "code_station,libelle_station,latitude_station,longitude_station,"
                                  "code_cours_eau,code_systeme_alti_site,altitude_ref_alti_station,en_service",
                    })
                    self._suggestions = candidates(rows, station, self._network.get("codes", []))
                if codes and any(code not in self._locations for code in codes):
                    rows = await self._client._get_rows("referentiel/stations", {
                        "code_station": ",".join(codes), "size": 6,
                    })
                    for row in rows:
                        self._locations[row["code_station"]] = {
                            "latitude": row["latitude_station"], "longitude": row["longitude_station"],
                            "name": row.get("libelle_station"),
                        }
        except (TimeoutError, VigicruesApiError, TypeError, KeyError, ValueError):
            _LOGGER.debug("Incomplete network metadata for %s", station.code)
        return official

    async def _optional_flow(self, code: str) -> list[Observation]:
        try:
            return await self._client.observations(code, "Q")
        except VigicruesApiError as err:
            _LOGGER.debug("Could not fetch flow for %s: %s", code, err)
            return []

    async def _rain(self, station: Station, hours: int, enabled: bool) -> Rain | None:
        if enabled:
            return await forecast(self._session, station, hours)
        return None

    def _with_basin(self, data, readings, rain, weather, heights=()):
        settings = self.config_entry.data
        now = datetime.now(UTC)
        details = {}
        rates = []
        for code, observations in readings.items():
            recent = [
                obs for obs in observations
                if timedelta(0) <= now - obs.observed_at <= timedelta(hours=2)
            ]
            rate = _rise_cm_per_hour(recent)
            if rate is not None:
                rates.append(rate)
            details[code] = {
                **self._locations.get(code, {}),
                "peak_delay_min": observed_delay(heights, observations),
                "rise_cm_h": rate,
                "height_m": recent[0].value / 1000 if recent else None,
                "observed_at": utc_iso(observations[0].observed_at) if observations else None,
            }
        peak = max(rates, default=None)
        signals = []
        if rain and rain.total_mm >= settings.get("rain_mm", 10) and (
            rain.peak_probability >= settings.get("rain_probability", 70)
        ):
            signals.append("rain")
        if peak is not None and peak >= settings.get("upstream_rise", 10):
            signals.append("upstream")
        state = "combined" if len(signals) == 2 else next(iter(signals), None)
        if not signals and (weather or readings):
            incomplete = (weather and rain is None) or len(rates) < len(readings)
            state = "incomplete" if incomplete else "clear"
        saturation = None
        porosity = settings.get("porosity")
        if porosity and rain and rain.moisture is not None:
            saturation = min(100, round(100 * rain.moisture / porosity, 1))
        wet = None
        if rain and rain.past_mm is not None and rain.moisture is not None:
            wet = rain.past_mm >= settings.get("past_threshold", 20) and (
                rain.moisture >= settings.get("moisture_threshold", 35)
            )
        return replace(
            data, saturation=saturation, wet_context=wet, rain=rain, upstream_rate=peak, upstream_details=details, basin_watch=state
        )

    async def _async_station(self) -> Station:
        if self._station is not None:
            return self._station

        station_code = self.config_entry.data.get(CONF_STATION_CODE)
        if station_code:
            self._station = await self._client.get_station(station_code)
            return self._station

        latitude = float(self.config_entry.data[CONF_LATITUDE])
        longitude = float(self.config_entry.data[CONF_LONGITUDE])
        radius_km = float(self.config_entry.data.get(CONF_RADIUS_KM, DEFAULT_RADIUS_KM))
        self._station = await self._client.find_nearest_station(
            latitude,
            longitude,
            radius_km,
        )
        return self._station

    def _build_data(
        self,
        station: Station,
        height_obs: list[Observation],
        flow_obs: list[Observation],
    ) -> VigicruesAlertData:
        latest_height = height_obs[0] if height_obs else None
        latest_flow = flow_obs[0] if flow_obs else None

        water_level_m = latest_height.value / 1000 if latest_height else None
        flow_m3_s = latest_flow.value / 1000 if latest_flow else None
        rise_cm_h = _rise_cm_per_hour(height_obs)

        forecast_hours = int(
            self.config_entry.data.get(CONF_FORECAST_HOURS, DEFAULT_FORECAST_HOURS)
        )
        forecast_height_m = None
        if water_level_m is not None and rise_cm_h is not None:
            forecast_height_m = water_level_m + (rise_cm_h / 100) * forecast_hours

        risk_level, alert_reason = self._risk_level(
            water_level_m,
            rise_cm_h,
            forecast_height_m,
        )

        return VigicruesAlertData(
            station=station,
            water_level_m=water_level_m,
            flow_m3_s=flow_m3_s,
            height_observed_at=latest_height.observed_at if latest_height else None,
            flow_observed_at=latest_flow.observed_at if latest_flow else None,
            rise_cm_h=rise_cm_h,
            forecast_height_m=forecast_height_m,
            risk_level=risk_level,
            alert_reason=alert_reason,
        )

    def _risk_level(
        self,
        water_level_m: float | None,
        rise_cm_h: float | None,
        forecast_height_m: float | None,
    ) -> tuple[str, str]:
        warning_height = self.config_entry.data.get(CONF_WARNING_HEIGHT_M)
        critical_height = self.config_entry.data.get(CONF_CRITICAL_HEIGHT_M)
        warning_rise = float(
            self.config_entry.data.get(
                CONF_WARNING_RISE_CM_H,
                DEFAULT_WARNING_RISE_CM_H,
            )
        )
        critical_rise = float(
            self.config_entry.data.get(
                CONF_CRITICAL_RISE_CM_H,
                DEFAULT_CRITICAL_RISE_CM_H,
            )
        )

        if water_level_m is None:
            return RISK_WATCH, "aucune hauteur d'eau recente"

        if critical_height is not None and water_level_m >= float(critical_height):
            return RISK_CRITICAL, "hauteur critique atteinte"

        if critical_height is not None and forecast_height_m is not None:
            if forecast_height_m >= float(critical_height):
                return RISK_CRITICAL, "hauteur critique anticipee"

        if rise_cm_h is not None and rise_cm_h >= critical_rise:
            return RISK_CRITICAL, "montee tres rapide"

        if warning_height is not None and water_level_m >= float(warning_height):
            return RISK_WARNING, "hauteur de vigilance atteinte"

        if warning_height is not None and forecast_height_m is not None:
            if forecast_height_m >= float(warning_height):
                return RISK_WARNING, "hauteur de vigilance anticipee"

        if rise_cm_h is not None and rise_cm_h >= warning_rise:
            return RISK_WARNING, "montee rapide"

        if rise_cm_h is not None and rise_cm_h > 0:
            return RISK_WATCH, "niveau en hausse"

        return RISK_CLEAR, "pas de signal local"


def _rise_cm_per_hour(observations: list[Observation]) -> float | None:
    """Compute a robust recent trend in centimeters per hour."""
    if len(observations) < 2:
        return None

    newest = observations[0]
    candidates = [
        obs
        for obs in observations[1:]
        if (newest.observed_at - obs.observed_at).total_seconds() >= 1800
    ]
    if not candidates:
        return None

    oldest = candidates[-1]
    hours = (newest.observed_at - oldest.observed_at).total_seconds() / 3600
    if hours <= 0:
        return None

    direct_slope = ((newest.value - oldest.value) / 10) / hours
    pairwise_slopes = []
    ordered = list(reversed(observations))
    for previous, current in zip(ordered, ordered[1:], strict=False):
        delta_h = (current.observed_at - previous.observed_at).total_seconds() / 3600
        if delta_h > 0:
            pairwise_slopes.append(((current.value - previous.value) / 10) / delta_h)

    if not pairwise_slopes:
        return round(direct_slope, 2)
    return round(mean([direct_slope, mean(pairwise_slopes)]), 2)


def utc_iso(value: datetime | None) -> str | None:
    """Return an ISO timestamp for extra state attributes."""
    if value is None:
        return None
    return value.astimezone(UTC).isoformat()
