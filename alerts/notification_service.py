import logging
import os
from typing import List
from twilio.http.http_client import TwilioHttpClient
from twilio.rest import Client

TWILIO_TIMEOUT_SECONDS = 10


class NotificationService:
    def __init__(self):
        self.client = Client(
            os.environ["TWILIO_SID"],
            os.environ["TWILIO_AUTH_TOKEN"],
            http_client=TwilioHttpClient(timeout=TWILIO_TIMEOUT_SECONDS),
        )
        self.from_phone: str = os.environ["TWILIO_PHONE"]
        self.logger: logging.Logger = logging.getLogger(__name__)
        self.logger.setLevel(logging.INFO)

    def send_alert(self, message: str, subscribers: List[str]) -> None:
        # One bad number must not stop everyone else from getting the alert.
        failures = 0
        for phone in subscribers:
            try:
                self.client.messages.create(body=message, from_=self.from_phone, to=phone)
                self.logger.info(f"Sent alert to phone {phone}: {message}")
            except Exception as e:
                failures += 1
                self.logger.error(f"Error sending alert to {phone}: {e}")

        if subscribers and failures == len(subscribers):
            # Total failure (e.g. Twilio outage or bad credentials): raise so the alert is not
            # marked as sent and the next run retries it.
            raise RuntimeError(f"Failed to send alert to all {failures} subscribers")
        if failures:
            self.logger.error(f"Alert failed for {failures}/{len(subscribers)} subscribers")
