from django.test import SimpleTestCase

from apps.galleries.analytics import gallery_metrics


class GalleryInsightTests(SimpleTestCase):
    def test_previous_period_including_zero_baselines(self):
        report = {
            "counts": dict(views=6, visitors=0, favorites=2, downloads=0),
            "previous": dict(views=4, visitors=3, favorites=0, downloads=0),
        }
        self.assertEqual([metric[3] for metric in gallery_metrics(report)],
                         ["+50.0%", "-100.0%", "New", "0%"])

    def test_no_comparison_or_revenue_in_strip(self):
        report = {"counts": dict(views=1, visitors=1, favorites=0, downloads=0, revenue=100)}
        metrics = list(gallery_metrics(report))
        self.assertEqual([metric[0] for metric in metrics],
                         ["Total views", "Unique visitors", "Favorites", "Downloads"])
        self.assertTrue(all(not metric[3] for metric in metrics))
