import unittest
from unittest.mock import MagicMock
from alerts.earthquake_alert import EarthquakeAlert, USGS_TIMEOUT, in_region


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


# Real, significant U.S. earthquakes. Every one of these must alert. Several (Aleutians,
# Alaska Peninsula, Gulf of Alaska, Panhandle) were silently excluded by the old Alaska box.
MUST_ALERT = [
    ("2026 M7.4 Attu Station, Aleutians (missed in prod)", 7.4, 51.7693, 177.1494),
    ("1965 M8.7 Rat Islands", 8.7, 51.21, 178.50),
    ("1946 M8.6 Unimak Island", 8.6, 52.75, -163.50),
    ("2021 M8.2 Chignik", 8.2, 55.364, -157.888),
    ("2020 M7.8 Simeonof Island", 7.8, 55.03, -158.52),
    ("2018 M7.9 Gulf of Alaska", 7.9, 56.00, -149.10),
    ("1964 M9.2 Prince William Sound", 9.2, 60.91, -147.34),
    ("2018 M7.1 Anchorage", 7.1, 61.35, -149.96),
    ("1958 M7.8 Lituya Bay (Panhandle)", 7.8, 58.60, -137.10),
    ("2013 M7.5 Craig (Panhandle)", 7.5, 55.39, -134.65),
    ("1975 M7.7 Kalapana, Hawaii", 7.7, 19.30, -155.00),
    ("1906 M7.9 San Francisco", 7.9, 37.75, -122.55),
    ("2019 M7.1 Ridgecrest", 7.1, 35.77, -117.60),
    ("1700 M9.0 Cascadia (offshore WA)", 9.0, 47.00, -125.50),
]

MUST_NOT_ALERT = [
    ("M6.8 Aleutians, below Alaska threshold", 6.8, 51.77, 177.15),
    ("M6.9 Hawaii, below Hawaii threshold", 6.9, 19.30, -155.00),
    ("M6.4 California, below CONUS threshold", 6.4, 37.75, -122.55),
    ("2011 M9.1 Tohoku, Japan", 9.1, 38.30, 142.37),
    ("1952 M9.0 Kamchatka, Russia", 9.0, 52.76, 160.06),
    ("M7.5 Komandorski Islands, Russia", 7.5, 55.00, 166.00),
    ("2017 M8.2 Chiapas, Mexico", 8.2, 15.02, -93.90),
    ("2010 M8.8 Chile", 8.8, -36.12, -72.90),
]


class TestRegions(unittest.TestCase):
    def setUp(self):
        self.alert = EarthquakeAlert(session=MagicMock())

    def test_historic_us_earthquakes_alert(self):
        for name, mag, lat, lon in MUST_ALERT:
            with self.subTest(name):
                self.assertTrue(self.alert.should_alert(quake(mag, lat, lon)))

    def test_non_us_or_small_earthquakes_do_not_alert(self):
        for name, mag, lat, lon in MUST_NOT_ALERT:
            with self.subTest(name):
                self.assertFalse(self.alert.should_alert(quake(mag, lat, lon)))

    def test_matching_region(self):
        self.assertEqual(self.alert.matching_region(quake(7.4, 51.77, 177.15)), "Alaska")
        self.assertEqual(self.alert.matching_region(quake(7.0, 35.77, -117.6)), "Continental US")
        self.assertEqual(self.alert.matching_region(quake(7.0, 19.3, -155.0)), "Hawaii")

    def test_in_region_wraps_antimeridian(self):
        box = {"minlatitude": 50, "maxlatitude": 72, "minlongitude": 172, "maxlongitude": -129}
        self.assertTrue(in_region(51.8, 179.9, box))
        self.assertTrue(in_region(51.8, -179.9, box))
        self.assertTrue(in_region(51.8, 180.0, box))
        self.assertTrue(in_region(51.8, -180.0, box))
        self.assertFalse(in_region(51.8, 171.0, box))
        self.assertFalse(in_region(51.8, -128.0, box))

    def test_null_magnitude_and_malformed_events_do_not_alert(self):
        self.assertFalse(self.alert.should_alert(quake(None, 51.77, 177.15)))
        self.assertFalse(self.alert.should_alert({"id": "x", "properties": {"mag": 8.0}}))


class TestFetch(unittest.TestCase):
    def test_fetch_data_single_worldwide_query_with_timeout(self):
        session = MagicMock()
        features = [quake(7.4, 51.77, 177.15)]
        session.get.return_value.json.return_value = {"features": features}
        alert = EarthquakeAlert(session=session)

        self.assertEqual(alert.fetch_data(), features)

        session.get.assert_called_once()
        _, kwargs = session.get.call_args
        self.assertEqual(kwargs["timeout"], USGS_TIMEOUT)
        params = kwargs["params"]
        self.assertEqual(params["minmagnitude"], 6.5)
        for key in ("minlatitude", "maxlatitude", "minlongitude", "maxlongitude"):
            self.assertNotIn(key, params)
        session.get.return_value.raise_for_status.assert_called_once()

    def test_lookback_window_tolerates_late_usgs_publication(self):
        # The M7.4 that was missed appeared in the USGS feed ~12 minutes after origin time.
        alert = EarthquakeAlert(session=MagicMock())
        self.assertGreaterEqual(int(alert.config.get("SECONDS_IN_PAST")), 30 * 60)

    def test_default_session_retries_transient_errors(self):
        alert = EarthquakeAlert()
        retries = alert.session.get_adapter("https://earthquake.usgs.gov").max_retries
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
        eq = {"id": "abc", "properties": {}}
        self.assertEqual(self.alert.get_ids(eq), ["abc"])


if __name__ == "__main__":
    unittest.main()
