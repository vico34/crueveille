"""Basin monitoring regression tests."""
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

from custom_components.vigicrues_alert.api import Observation, Station, VigicruesApiError
from custom_components.vigicrues_alert.basin import Rain, parse_rain, upstream
from custom_components.vigicrues_alert.config_flow import _clean_input
from custom_components.vigicrues_alert.coordinator import VigicruesAlertCoordinator
from custom_components.vigicrues_alert.sensor import SENSORS


class BasinTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = datetime.now(UTC)
        self.station = Station("A", "A", 44, 3)
        entry = MagicMock(data={"station_code": "A", "upstream_codes": "B, C"})
        with patch("custom_components.vigicrues_alert.coordinator.async_get_clientsession"):
            self.coordinator = VigicruesAlertCoordinator(MagicMock(), entry)
        self.data = self.coordinator._build_data(self.station, [Observation(900, self.now)], [])
        self.rain = Rain(12, 80, self.now + timedelta(hours=3))
        self.rising = [Observation(1200, self.now), Observation(1000, self.now - timedelta(hours=1))]

    def test_hourly_alignment(self):
        payload = {"hourly": {
            "time": ["2026-01-01T22:00", "2026-01-01T23:00", "2026-01-02T00:00"],
            "precipitation": [99, 2, 4], "precipitation_probability": [99, 50, 75],
        }}
        now = datetime(2026, 1, 1, 22, 30, tzinfo=UTC)
        rain = parse_rain(payload, now, 2)
        self.assertEqual((rain.total_mm, rain.peak_probability), (6, 75))
        with self.assertRaises(ValueError):
            parse_rain(payload, now, 3)

    def test_combined_signal_and_entities(self):
        result = self.coordinator._with_basin(self.data, {"B": self.rising}, self.rain, True)
        values = {sensor.key: sensor.value_fn(result) for sensor in SENSORS}
        self.assertEqual(values["basin_watch"], "combined")
        self.assertEqual(values["upstream_rate"], 20)
        self.assertEqual(values["risk_level"], self.data.risk_level)

    def test_missing_and_old_observations(self):
        old = [Observation(1500, self.now - timedelta(hours=4))]
        result = self.coordinator._with_basin(self.data, {"B": old}, None, True)
        self.assertEqual(result.basin_watch, "incomplete")
        self.assertIsNone(result.upstream_rate)

    def test_codes(self):
        settings = _clean_input({"station_code": "A", "upstream_codes": " b, B c "})
        self.assertEqual(settings["upstream_codes"], "B, C")
        with self.assertRaises(ValueError):
            _clean_input({"station_code": "A", "upstream_codes": "a"})

    async def test_partial_failure(self):
        async def observations(code, measure):
            if code == "B":
                raise VigicruesApiError("offline")
            return self.rising
        client = MagicMock()
        client.observations = observations
        results = await upstream(client, ["A", "B", "C"], "A")
        self.assertEqual(results, {"B": [], "C": self.rising})
        data = self.coordinator._with_basin(self.data, results, None, True)
        self.assertEqual(data.basin_watch, "upstream")
