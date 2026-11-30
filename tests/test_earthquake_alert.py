import unittest
from unittest.mock import MagicMock
from alerts.earthquake_alert import EarthquakeAlert, USGS_TIMEOUT


def quake(mag, lat, lon, id="test1", ids=None):
    return {
        "id": id,
        "properties": {
            "mag": mag,
            "place": "somewhere",
            "time": 1623943442000,
            "ids": ids if ids is not None else f",{id},",
        },
        "geometry": {"type": "Point", "coordinates": [lon, lat, 10.0]},
    }


MUST_ALERT = [
    ("1964 M9.2 Prince William Sound", 9.2, 60.91, -147.34),
    ("2018 M7.1 Anchorage", 7.1, 61.35, -149.96),
    ("2002 M7.9 Denali", 7.9, 63.52, -147.44),
    ("1958 M7.8 Lituya Bay", 7.8, 58.23, -136.71),
    ("1972 M7.6 Sitka", 7.6, 56.67, -135.92),
    ("2013 M7.5 Craig", 7.5, 55.23, -134.86),
    ("2025 M7.0 Hubbard Glacier", 7.0, 60.31, -139.54),
    ("1975 M7.7 Kalapana, Hawaii", 7.7, 19.30, -155.00),
    ("1906 M7.9 San Francisco", 7.9, 37.75, -122.55),
    ("2019 M7.1 Ridgecrest", 7.1, 35.77, -117.60),
    ("1700 M9.0 Cascadia", 9.0, 47.00, -125.50),
    ("1811 M7.5 New Madrid", 7.5, 36.60, -89.60),
    ("1886 M7.0 Charleston", 7.0, 32.90, -80.00),
    ("M7.0 Key West", 7.0, 24.55, -81.78),
    ("M7.0 El Paso", 7.0, 31.76, -106.49),
    ("M7.0 Nogales, AZ", 7.0, 31.34, -110.94),
]

# The Aleutian Trench is intentionally not monitored (see README).
MUST_NOT_ALERT = [
    ("2026 M7.4 Attu Station, Aleutians", 7.4, 51.77, 177.15),
    ("1965 M8.7 Rat Islands", 8.7, 51.21, 178.50),
    ("2021 M8.2 Chignik", 8.2, 55.36, -157.89),
    ("M6.9 Anchorage, below Alaska threshold", 6.9, 61.35, -149.96),
    ("M6.9 Juneau, below Alaska threshold", 6.9, 58.30, -134.42),
    ("2012 M7.8 Haida Gwaii, Canada", 7.8, 52.74, -132.10),
    ("M7.5 Whitehorse, Canada", 7.5, 60.72, -135.06),
    ("M6.9 Hawaii, below Hawaii threshold", 6.9, 19.30, -155.00),
    ("2009 M6.9 Gulf of California, Mexico", 6.9, 29.04, -112.90),
    ("2015 M6.7 Topolobampo, Mexico", 6.7, 24.91, -109.62),
    ("M6.4 California, below threshold", 6.4, 37.75, -122.55),
    ("2011 M9.1 Tohoku, Japan", 9.1, 38.30, 142.37),
    ("2017 M8.2 Chiapas, Mexico", 8.2, 15.02, -93.90),
]


class TestRegions(unittest.TestCase):
    def setUp(self):
        self.alert = EarthquakeAlert(session=MagicMock())

    def test_must_alert(self):
        for name, mag, lat, lon in MUST_ALERT:
            with self.subTest(name):
                self.assertTrue(self.alert.should_alert(quake(mag, lat, lon)))

    def test_must_not_alert(self):
        for name, mag, lat, lon in MUST_NOT_ALERT:
            with self.subTest(name):
                self.assertFalse(self.alert.should_alert(quake(mag, lat, lon)))

    def test_matching_region(self):
        self.assertEqual(self.alert.matching_region(quake(7.1, 61.35, -149.96)), "Alaska")
        self.assertEqual(self.alert.matching_region(quake(7.0, 58.30, -134.42)), "Southeast Alaska")
        self.assertEqual(self.alert.matching_region(quake(7.0, 35.77, -117.6)), "Western US")
        self.assertEqual(self.alert.matching_region(quake(7.0, 36.60, -89.60)), "Eastern US")
        self.assertEqual(self.alert.matching_region(quake(7.0, 19.3, -155.0)), "Hawaii")

    def test_null_magnitude_and_malformed_events_do_not_alert(self):
        self.assertFalse(self.alert.should_alert(quake(None, 61.35, -149.96)))
        self.assertFalse(self.alert.should_alert({"id": "x", "properties": {"mag": 8.0}}))


class TestFetch(unittest.TestCase):
    def test_fetch_data_single_worldwide_query_with_timeout(self):
        session = MagicMock()
        features = [quake(7.1, 61.35, -149.96)]
        session.get.return_value.json.return_value = {"features": features}
        alert = EarthquakeAlert(session=session)

        self.assertEqual(alert.fetch_data(), features)

        session.get.assert_called_once()
        _, kwargs = session.get.call_args
        self.assertEqual(kwargs["timeout"], USGS_TIMEOUT)
        self.assertEqual(kwargs["params"]["minmagnitude"], 6.5)
        session.get.return_value.raise_for_status.assert_called_once()

    def test_lookback_window_tolerates_late_usgs_publication(self):
        alert = EarthquakeAlert(session=MagicMock())
        self.assertGreaterEqual(int(alert.config.get("SECONDS_IN_PAST")), 30 * 60)

    def test_default_session_retries_transient_errors(self):
        retries = EarthquakeAlert().session.get_adapter("https://earthquake.usgs.gov").max_retries
        self.assertGreaterEqual(retries.total, 1)
        self.assertIn(504, retries.status_forcelist)


class TestFormatting(unittest.TestCase):
    def setUp(self):
        self.alert = EarthquakeAlert(session=MagicMock())

    def test_format_alert(self):
        earthquake = {
            "properties": {
                "mag": 6.5,
                "place": "5 km NE of Detroit, Michigan",
                "time": 1623943442000,
            }
        }
        formatted_alert = self.alert.format_alert(earthquake)
        self.assertIn("ALERT!", formatted_alert)
        self.assertIn(
            "6.5 magnitude earthquake detected 5 km NE of Detroit, Michigan",
            formatted_alert,
        )

    def test_get_ids_includes_all_network_aliases(self):
        eq = quake(7.4, 51.77, 177.15, id="us6000uee5", ids=",us6000uee5,attpaoox,aka2026xrhoeg,")
        self.assertEqual(self.alert.get_ids(eq), ["us6000uee5", "attpaoox", "aka2026xrhoeg"])

    def test_get_ids_without_aliases(self):
        self.assertEqual(self.alert.get_ids({"id": "abc", "properties": {}}), ["abc"])


if __name__ == "__main__":
    unittest.main()
