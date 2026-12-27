from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from django.test import SimpleTestCase, override_settings

from .gallery_timeline import activity_timeline


@override_settings(USE_TZ=True, TIME_ZONE="UTC")
class GalleryTimelineTests(SimpleTestCase):
    def event(self, actor=1, kind="client_viewed", day=0, gallery=1):
        return SimpleNamespace(
            created_at=datetime(2026, 12, 26, 12, tzinfo=timezone.utc) - timedelta(days=day),
            actor_id=actor, actor=SimpleNamespace(full_name="Test Client") if actor else None,
            actor_type="client", event_type=kind, gallery_id=gallery, title="Gallery event",
            get_actor_type_display=lambda: "Client",
        )

    def test_only_consecutive_identified_visits_group(self):
        events = [self.event(), self.event(), self.event(actor=2), self.event(actor=None),
                  self.event(actor=None), self.event(kind="permission_changed"), self.event()]
        rows = activity_timeline(events)[0]["rows"]
        self.assertEqual([len(row["events"]) for row in rows], [2, 1, 1, 1, 1, 1])
        self.assertEqual([event for row in rows for event in row["events"]], events)
        self.assertEqual(rows[0]["initials"], "TC")

    def test_local_dates_and_galleries_are_separate(self):
        days = activity_timeline([self.event(), self.event(gallery=2), self.event(day=1)])
        self.assertEqual([len(group["rows"]) for group in days], [2, 1])

    def test_empty_and_repeated_non_visit_events(self):
        self.assertEqual(activity_timeline([]), [])
        events = [self.event(kind="photos_deleted") for _ in range(2)]
        self.assertEqual(len(activity_timeline(events)[0]["rows"]), 2)
