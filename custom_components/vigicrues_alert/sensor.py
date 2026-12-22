"""Sensors for Vigicrues Alert."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import VigicruesAlertCoordinator, VigicruesAlertData, utc_iso
from .entity import VigicruesAlertEntity

CM_PER_HOUR = "cm/h"
M3_PER_SECOND = "m3/s"
KM = "km"


@dataclass(frozen=True, kw_only=True)
class VigicruesSensorDescription(SensorEntityDescription):
    """Sensor description."""

    value_fn: Callable[[VigicruesAlertData], Any]


SENSORS: tuple[VigicruesSensorDescription, ...] = (
    VigicruesSensorDescription(
        key="official_level", translation_key="official_level",
        value_fn=lambda data: data.official.get("level"),
    ),
    VigicruesSensorDescription(
        key="past_rain", translation_key="past_rain", native_unit_of_measurement="mm",
        value_fn=lambda data: data.rain.past_mm if data.rain else None,
    ),
    VigicruesSensorDescription(
        key="saturation", translation_key="saturation", native_unit_of_measurement="%",
        value_fn=lambda data: data.saturation,
    ),
    VigicruesSensorDescription(
        key="soil_moisture", translation_key="soil_moisture", native_unit_of_measurement="%",
        value_fn=lambda data: data.rain.moisture if data.rain else None,
    ),
    VigicruesSensorDescription(
        key="wet_context", translation_key="wet_context",
        value_fn=lambda data: None if data.wet_context is None else (
            "humide" if data.wet_context else "sous_seuil"
        ),
    ),
    VigicruesSensorDescription(
        key="suggestions", translation_key="suggestions",
        value_fn=lambda data: len(data.suggestions),
    ),
    VigicruesSensorDescription(
        key="rain_total",
        translation_key="rain_total",
        native_unit_of_measurement="mm",
        value_fn=lambda data: data.rain.total_mm if data.rain else None,
    ),
    VigicruesSensorDescription(
        key="rain_probability",
        translation_key="rain_probability",
        native_unit_of_measurement="%",
        value_fn=lambda data: data.rain.peak_probability if data.rain else None,
    ),
    VigicruesSensorDescription(
        key="upstream_rate",
        translation_key="upstream_rate",
        native_unit_of_measurement=CM_PER_HOUR,
        value_fn=lambda data: data.upstream_rate,
    ),
    VigicruesSensorDescription(
        key="basin_watch",
        translation_key="basin_watch",
        device_class=SensorDeviceClass.ENUM,
        options=["clear", "incomplete", "rain", "upstream", "combined"],
        value_fn=lambda data: data.basin_watch,
    ),
    VigicruesSensorDescription(
        key="water_level",
        translation_key="water_level",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.METERS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
        value_fn=lambda data: data.water_level_m,
    ),
    VigicruesSensorDescription(
        key="flow",
        translation_key="flow",
        native_unit_of_measurement=M3_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda data: data.flow_m3_s,
    ),
    VigicruesSensorDescription(
        key="rise_rate",
        translation_key="rise_rate",
        native_unit_of_measurement=CM_PER_HOUR,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda data: data.rise_cm_h,
    ),
    VigicruesSensorDescription(
        key="forecast_height",
        translation_key="forecast_height",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.METERS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
        value_fn=lambda data: data.forecast_height_m,
    ),
    VigicruesSensorDescription(
        key="risk_level",
        translation_key="risk_level",
        value_fn=lambda data: data.risk_level,
    ),
    VigicruesSensorDescription(
        key="station_distance",
        translation_key="station_distance",
        native_unit_of_measurement=KM,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda data: data.station.distance_km,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensors."""
    coordinator: VigicruesAlertCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = [VigicruesSensor(coordinator, description) for description in SENSORS]
    for code in entry.data.get("upstream_codes", "").replace(",", " ").split():
        entities.append(UpstreamSensor(coordinator, code))
    async_add_entities(entities)


class VigicruesSensor(VigicruesAlertEntity, SensorEntity):
    """Vigicrues computed sensor."""

    entity_description: VigicruesSensorDescription

    def __init__(
        self,
        coordinator: VigicruesAlertCoordinator,
        description: VigicruesSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = (
            f"{coordinator.config_entry.entry_id}_{description.key}"
        )

    @property
    def native_value(self) -> Any:
        """Return sensor state."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra attributes."""
        data = self.coordinator.data
        key = self.entity_description.key
        if key == "official_level":
            return {**data.official, "source": "https://www.vigicrues.gouv.fr/"}
        if key == "suggestions":
            return {"candidates": data.suggestions}
        if key == "water_level":
            return {
                "latitude": data.station.latitude, "longitude": data.station.longitude,
                "station_code": data.station.code, "station_name": data.station.label,
                "station_latitude": data.station.latitude, "station_longitude": data.station.longitude,
                "height_observed_at": utc_iso(data.height_observed_at),
                "flow_observed_at": utc_iso(data.flow_observed_at), "alert_reason": data.alert_reason,
            }
        if self.entity_description.key in ("saturation", "past_rain", "soil_moisture", "wet_context", "rain_total", "rain_probability", "basin_watch"):
            return {
                "station_code": data.station.code,
                "weather_source": "Open-Meteo (https://open-meteo.com/)",
                "forecast_end": utc_iso(data.rain.end) if data.rain else None,
                "forecast_hours": self.coordinator.config_entry.data.get("forecast_hours", 3),
            }
        if self.entity_description.key == "upstream_rate":
            return {"stations": data.upstream_details}
        return {
            "station_code": data.station.code,
            "station_name": data.station.label,
            "station_latitude": data.station.latitude,
            "station_longitude": data.station.longitude,
            "height_observed_at": utc_iso(data.height_observed_at),
            "flow_observed_at": utc_iso(data.flow_observed_at),
            "alert_reason": data.alert_reason,
        }


class UpstreamSensor(VigicruesAlertEntity, SensorEntity):
    """Geolocated water level for the native interactive map."""

    _attr_native_unit_of_measurement = UnitOfLength.METERS
    _attr_icon = "mdi:waves-arrow-up"

    def __init__(self, coordinator, code):
        super().__init__(coordinator)
        self.code = code
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_upstream_{code}"
        self._attr_name = f"Amont {code}"

    @property
    def native_value(self):
        return self.coordinator.data.upstream_details.get(self.code, {}).get("height_m")

    @property
    def extra_state_attributes(self):
        return {"station_code": self.code, **self.coordinator.data.upstream_details.get(self.code, {})}
