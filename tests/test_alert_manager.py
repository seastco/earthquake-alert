import unittest
from unittest.mock import MagicMock, patch
from alerts.alert_manager import AlertManager
from alerts.earthquake_alert import EarthquakeAlert
from tests.test_earthquake_alert import quake

SUBSCRIBERS = ["+1234567890", "+0987654321"]


class TestAlertManager(unittest.TestCase):
    def setUp(self):
        self.notifications = MagicMock()
        self.sent_alerts = MagicMock()
        self.sent_alerts.alert_already_sent.return_value = False
        self.subscribers = MagicMock()
        self.subscribers.get_subscribers.return_value = SUBSCRIBERS
        self.manager = AlertManager(
            notification_service=self.notifications,
            sent_alerts_table=self.sent_alerts,
            subscribers_table=self.subscribers,
        )

    def run_with(self, features):
        alert = EarthquakeAlert(session=MagicMock())
        alert.fetch_data = MagicMock(return_value=features)
        with patch("alerts.alert_factory.AlertFactory.create_alert", return_value=alert):
            self.manager.process_alerts(["earthquake"])

    def test_sends_qualifying_alert_and_stores_all_ids(self):
        self.run_with(
            [
                quake(7.1, 61.35, -149.96, id="us1", ids=",us1,ak1,"),
                quake(4.0, 36.0, -115.0, id="small"),
            ]
        )
        self.notifications.send_alert.assert_called_once()
        message, subscribers = self.notifications.send_alert.call_args[0]
        self.assertIn("ALERT! 7.1 magnitude earthquake", message)
        self.assertEqual(subscribers, SUBSCRIBERS)
        self.sent_alerts.alert_already_sent.assert_called_once_with(["us1", "ak1"])
        self.sent_alerts.store_sent_alerts.assert_called_once_with(["us1", "ak1"])

    def test_skips_already_sent(self):
        self.sent_alerts.alert_already_sent.return_value = True
        self.run_with([quake(7.1, 61.35, -149.96)])
        self.notifications.send_alert.assert_not_called()
        self.sent_alerts.store_sent_alerts.assert_not_called()
        self.subscribers.get_subscribers.assert_not_called()

    def test_no_qualifying_quakes_does_not_touch_storage(self):
        self.run_with([quake(5.0, 61.35, -149.96)])
        self.notifications.send_alert.assert_not_called()
        self.sent_alerts.alert_already_sent.assert_not_called()

    def test_each_alert_stored_before_next_is_sent(self):
        order = []
        self.notifications.send_alert.side_effect = lambda m, s: order.append("send")
        self.sent_alerts.store_sent_alerts.side_effect = lambda ids: order.append(("store", ids))
        self.run_with([quake(7.1, 61.35, -149.96, id="a"), quake(7.1, 61.3, -150.0, id="b")])
        self.assertEqual(order, ["send", ("store", ["a"]), "send", ("store", ["b"])])

    def test_failed_send_is_not_marked_sent(self):
        self.notifications.send_alert.side_effect = RuntimeError("twilio down")
        with self.assertRaises(RuntimeError):
            self.run_with([quake(7.1, 61.35, -149.96)])
        self.sent_alerts.store_sent_alerts.assert_not_called()


if __name__ == "__main__":
    unittest.main()
