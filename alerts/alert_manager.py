import logging
from typing import List
from .alert_factory import AlertFactory
from .notification_service import NotificationService
from storage.alerts import SentAlerts
from storage.subscribers import Subscribers

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class AlertManager:
    def __init__(
        self,
        notification_service: NotificationService = None,
        sent_alerts_table: SentAlerts = None,
        subscribers_table: Subscribers = None,
    ):
        self.notification_service = notification_service or NotificationService()
        self.sent_alerts_table = sent_alerts_table or SentAlerts()
        self.subscribers_table = subscribers_table or Subscribers()

    def process_alerts(self, alert_types: List[str]) -> None:
        subscribers = None

        for alert_type in alert_types:
            alert = AlertFactory.create_alert(alert_type)
            data = alert.fetch_data()
            logger.info(f"Fetched {len(data)} {alert_type} candidates")
            for item in data:
                if not alert.should_alert(item):
                    continue
                ids = alert.get_ids(item)
                if self.sent_alerts_table.alert_already_sent(ids):
                    continue

                message = alert.format_alert(item)
                if subscribers is None:
                    subscribers = self.subscribers_table.get_subscribers()
                self.notification_service.send_alert(message, subscribers)
                # Record immediately after each send so a later failure (or a Lambda timeout)
                # doesn't cause this alert to be re-sent on the next run.
                self.sent_alerts_table.store_sent_alerts(ids)
