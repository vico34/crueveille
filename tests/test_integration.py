"""Regression tests for Hub'Eau refreshes and configuration changes."""

import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.vigicrues_alert.api import (
    Observation,
    Station,
    VigicruesApiClient,
    VigicruesApiError,
)
from custom_components.vigicrues_alert.config_flow import VigicruesAlertOptionsFlow
from custom_components.vigicrues_alert.coordinator import VigicruesAlertCoordinator


class HubEauTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        session = MagicMock()
        self.response = session.get.return_value.__aenter__.return_value
        self.response.status = 200
        self.client = VigicruesApiClient(session)

    async def test_invalid_payloads_and_timeout_are_api_errors(self):
        for payload in ({}, {"data": None}, {"data": [None]}):
            with self.subTest(payload=payload):
                self.response.json.return_value = payload
                with self.assertRaises(VigicruesApiError):
                    await self.client.observations("STATION_A", "H")
        for error in (ValueError("Invalid JSON"), TimeoutError()):
            with self.subTest(error=type(error)):
                self.response.json.side_effect = error
                with self.assertRaises(VigicruesApiError):
                    await self.client.observations("STATION_A", "H")

    async def test_numeric_observations_are_finite_and_ordered(self):
        self.response.json.return_value = {
            "data": [
                {"date_obs": "2026-12-21T07:00:00Z", "resultat_obs": 1000},
                {"date_obs": "2026-12-21T08:00:00Z", "resultat_obs": 1100},
            ]
        }
        observations = await self.client.observations("STATION_A", "H")
        self.assertEqual([obs.value for obs in observations], [1100, 1000])
        self.response.json.return_value["data"][1]["resultat_obs"] = "NaN"
        with self.assertRaises(VigicruesApiError):
            await self.client.observations("STATION_A", "H")

    async def test_station_at_exact_location_is_nearest(self):
        self.response.json.return_value = {
            "data": [
                {"code_station": "B", "latitude_station": 43.61, "longitude_station": 3.9},
                {"code_station": "A", "latitude_station": 43.6, "longitude_station": 3.9},
            ]
        }
        station = await self.client.find_nearest_station(43.6, 3.9, 10)
        self.assertEqual(station.code, "A")
        self.assertEqual(station.distance_km, 0)


class CoordinatorTests(unittest.IsolatedAsyncioTestCase):
    async def test_flow_failure_preserves_height_but_height_failure_is_reported(self):
        entry = MagicMock(data={"station_code": "STATION_A", "critical_height_m": 1, "weather_enabled": False})
        station = Station("STATION_A", "Test", 43.6, 3.9)
        with patch("custom_components.vigicrues_alert.coordinator.async_get_clientsession"):
            coordinator = VigicruesAlertCoordinator(MagicMock(), entry)
        coordinator._network_data = AsyncMock(return_value={})
        coordinator._client.get_station = AsyncMock(return_value=station)
        coordinator._client.observations = AsyncMock(
            side_effect=[
                [Observation(1200, datetime(2026, 12, 21, tzinfo=UTC))],
                VigicruesApiError("Flow unavailable"),
                VigicruesApiError("Height unavailable"),
                [],
            ]
        )

        data = await coordinator._async_update_data()
        self.assertEqual(data.water_level_m, 1.2)
        self.assertEqual(data.risk_level, "critical")
        self.assertIsNone(data.flow_m3_s)
        with self.assertRaises(UpdateFailed):
            await coordinator._async_update_data()


class OptionsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.entry = SimpleNamespace(
            data={"name": "CrueVeille", "station_code": "STATION_A", "warning_height_m": 2}
        )
        self.flow = VigicruesAlertOptionsFlow(self.entry)
        self.flow.hass = MagicMock()

    async def test_clearing_station_and_threshold_removes_saved_values(self):
        with patch("custom_components.vigicrues_alert.config_flow._async_resolve_station") as resolve:
            await self.flow.async_step_init(
                {"station_code": "", "warning_height_m": "", "latitude": 43.6, "longitude": 3.9}
            )
        resolve.assert_awaited_once()

        self.flow.hass.config_entries.async_update_entry.assert_called_once()
        saved = self.flow.hass.config_entries.async_update_entry.call_args.kwargs["data"]
        self.assertNotIn("station_code", saved)
        self.assertNotIn("warning_height_m", saved)
        self.assertEqual(saved["name"], "CrueVeille")

    async def test_invalid_number_returns_form_without_saving(self):
        result = await self.flow.async_step_init({"latitude": "nan", "longitude": 3.9})

        self.assertEqual(result["errors"], {"base": "invalid_number"})
        self.flow.hass.config_entries.async_update_entry.assert_not_called()

    async def test_unavailable_station_does_not_replace_saved_settings(self):
        with patch(
            "custom_components.vigicrues_alert.config_flow._async_resolve_station",
            side_effect=VigicruesApiError("Station unavailable"),
        ):
            result = await self.flow.async_step_init({"station_code": "STATION_B"})

        self.assertEqual(result["errors"], {"base": "cannot_connect"})
        self.flow.hass.config_entries.async_update_entry.assert_not_called()
