"""Network and antecedent conditions."""
from datetime import UTC, datetime, timedelta
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from custom_components.vigicrues_alert.api import Observation, Station
from custom_components.vigicrues_alert.basin import parse_rain
from custom_components.vigicrues_alert.network import candidates, discover, observed_delay


class NetworkTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.station = Station("A000000001", "Local", 44, 3)

    def test_peak_delay(self):
        now = datetime.now(UTC)
        local = [Observation(value, now - timedelta(minutes=i*15))
                 for i, value in enumerate([100, 140, 200, 150, 100])]
        remote = [Observation(o.value, o.observed_at - timedelta(minutes=45)) for o in local]
        self.assertEqual(observed_delay(local, remote), 45)
        self.assertIsNone(observed_delay(remote, local))
        self.assertIsNone(observed_delay(local[:3], remote))

    def test_same_river_and_reference(self):
        row = dict(code_station=self.station.code, latitude_station=44, longitude_station=3,
                   altitude_ref_alti_station=10, code_systeme_alti_site=1,
                   code_cours_eau="river", en_service=True)
        other = dict(row, code_station="B000000001", altitude_ref_alti_station=15)
        rows = [row, other, dict(other, code_cours_eau="other"),
                dict(other, code_systeme_alti_site=2), dict(other, altitude_ref_alti_station=8)]
        self.assertEqual(len(candidates(rows, self.station, [])), 1)

    async def test_unrelated_reach_is_not_used(self):
        feed = {"features": [{"properties": {"CdEntCru": "AB", "LbEntCru": "Test", "NivInfViCr": 2},
                              "geometry": {"type": "LineString", "coordinates": [[3, 44]]}}]}
        members = {"ListEntVigiCru": [{"aNMoinsUn": [{"CdEntVigiCruInferieur": "other"}]}]}
        with patch("custom_components.vigicrues_alert.network.get_json", side_effect=[feed, members]):
            self.assertEqual(await discover(None, self.station, {}), {})

    def test_past_and_future_are_separate(self):
        now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
        hourly = {"time": [(now + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M")
                           for i in range(-23, 2)],
                  "precipitation": [1]*24 + [5], "precipitation_probability": [70]*25,
                  "soil_moisture_0_to_1cm": [0.4]*25}
        rain = parse_rain({"hourly": hourly}, now, 1)
        self.assertEqual((rain.past_mm, rain.moisture, rain.total_mm), (24, 40, 5))
