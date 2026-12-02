"""Calendar-month GDPR response reminders (not an automatic compliance claim)."""
import unittest
from datetime import datetime,timezone
from demo_privacy import response_due_at, privacy_reminder_stage
from datetime import timedelta


class PrivacyDeadlineTests(unittest.TestCase):
    def test_month_end_and_year_rollover(self):
        self.assertEqual(
            response_due_at(datetime(2025,1,31,10,tzinfo=timezone.utc)),
            datetime(2025,2,28,10,tzinfo=timezone.utc),
        )
        self.assertEqual(
            response_due_at(datetime(2024,1,31,10,tzinfo=timezone.utc)),
            datetime(2024,2,29,10,tzinfo=timezone.utc),
        )
        self.assertEqual(
            response_due_at(datetime(2026,12,15,18,tzinfo=timezone.utc)),
            datetime(2027,1,15,18,tzinfo=timezone.utc),
        )

    def test_reminder_stages_and_overdue_recurrence(self):
        start = datetime(2026, 12, 2, 10, tzinfo=timezone.utc)
        for day, expected in ((0,"received"),(3,"day3"),(7,"day7"),(14,"day14"),(20,"day20"),(28,"due_soon"),(31,"overdue0"),(34,"overdue1")):
            with self.subTest(day=day):
                self.assertEqual(privacy_reminder_stage(start,start+timedelta(days=day)), expected)
