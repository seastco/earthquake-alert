import os
import unittest
from unittest.mock import MagicMock, patch
from alerts.notification_service import NotificationService

ENV = {"TWILIO_SID": "ACtest", "TWILIO_AUTH_TOKEN": "token", "TWILIO_PHONE": "+15555550100"}


class TestNotificationService(unittest.TestCase):
    def setUp(self):
        env_patch = patch.dict(os.environ, ENV)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.service = NotificationService()
        self.service.client = MagicMock()

    def test_one_bad_number_does_not_block_others(self):
        def create(body, from_, to):
            if to == "+2":
                raise Exception("invalid number")

        self.service.client.messages.create.side_effect = create
        self.service.send_alert("msg", ["+1", "+2", "+3"])
        sent_to = [c.kwargs["to"] for c in self.service.client.messages.create.call_args_list]
        self.assertEqual(sent_to, ["+1", "+2", "+3"])

    def test_total_failure_raises(self):
        self.service.client.messages.create.side_effect = Exception("auth failed")
        with self.assertRaises(RuntimeError):
            self.service.send_alert("msg", ["+1", "+2"])

    def test_twilio_client_has_timeout(self):
        self.assertIsNotNone(NotificationService().client.http_client.timeout)


if __name__ == "__main__":
    unittest.main()
