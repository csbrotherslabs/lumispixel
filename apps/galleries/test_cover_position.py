"""Persisted gallery framing and shared client cover rendering."""
from types import SimpleNamespace
from django.test import TestCase
from django.template.loader import render_to_string
from apps.accounts.models import User, PhotographerProfile
from .forms import GalleryForm
from .models import Gallery


class GalleryCoverPositionTests(TestCase):
    def setUp(self):
        self.owner = PhotographerProfile.objects.create(
            user=User.objects.create_user(email='cover-owner@example.test'), slug='cover-owner')
        self.data = {'name': 'Cover framing', 'status': 'draft', 'visibility': 'private',
                     'design_template': Gallery.DesignTemplate.KIMONO_MASONRY,
                     'cover_position_x': 0, 'cover_position_y': 23}

    def test_create_edit_and_omitted_positions_retain_saved_framing(self):
        form = GalleryForm(self.data, photographer=self.owner)
        self.assertTrue(form.is_valid(), form.errors)
        gallery = form.save()
        gallery.refresh_from_db()
        self.assertEqual((gallery.cover_position_x, gallery.cover_position_y), (0, 23))
        data = dict(self.data, cover_position_x=100, cover_position_y=80)
        form = GalleryForm(data, instance=gallery, photographer=self.owner)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        data.pop('cover_position_x'); data.pop('cover_position_y')
        form = GalleryForm(data, instance=gallery, photographer=self.owner)
        self.assertTrue(form.is_valid(), form.errors)
        form.save(); gallery.refresh_from_db()
        self.assertEqual((gallery.cover_position_x, gallery.cover_position_y), (100, 80))
        self.assertEqual(Gallery(photographer=self.owner).cover_position_y, 50)

    def test_out_of_bounds_positions_are_rejected_and_bound_values_preserved(self):
        for value in [-1, 101, 'invalid']:
            form = GalleryForm(dict(self.data, cover_position_y=value), photographer=self.owner)
            self.assertFalse(form.is_valid())
            self.assertIn('cover_position_y', form.errors)
            self.assertEqual(str(form['cover_position_x'].value()), '0')

    def test_all_designs_render_saved_cover_position(self):
        from .test_tiled_watermarks import gallery_context, DESIGNS
        context = gallery_context()
        context['gallery'].cover_image = SimpleNamespace(url='/cover.jpg')
        context['gallery'].cover_position_x = 0
        context['gallery'].cover_position_y = 23
        for design in DESIGNS:
            html = render_to_string(f'galleries/designs/{design}.html', context)
            self.assertIn('background-position:0% 23%', html)

    def test_zoom_persists_and_omitted_value_retains_saved_zoom(self):
        form = GalleryForm(dict(self.data, cover_zoom=175), photographer=self.owner)
        self.assertTrue(form.is_valid(), form.errors)
        gallery = form.save()
        gallery.refresh_from_db()
        self.assertEqual(gallery.cover_zoom, 175)
        form = GalleryForm(self.data, instance=gallery, photographer=self.owner)
        self.assertTrue(form.is_valid(), form.errors)
        form.save(); gallery.refresh_from_db()
        self.assertEqual(gallery.cover_zoom, 175)
        self.assertEqual(Gallery(photographer=self.owner).cover_zoom, 100)

    def test_zoom_validation_rejects_out_of_range_and_non_integer_values(self):
        for value in [99, 301, 'invalid', '150.5']:
            form = GalleryForm(dict(self.data, cover_zoom=value), photographer=self.owner)
            self.assertFalse(form.is_valid())
            self.assertIn('cover_zoom', form.errors)

    def test_saved_zoom_is_passed_to_every_gallery_design(self):
        from .test_tiled_watermarks import gallery_context, DESIGNS
        context = gallery_context()
        context['gallery'].cover_image = SimpleNamespace(url='/cover.jpg')
        context['gallery'].cover_zoom = 175
        for design in DESIGNS:
            html = render_to_string(f'galleries/designs/{design}.html', context)
            self.assertIn('data-gallery-cover-zoom="175"', html)
            self.assertIn('gallery_cover_zoom.js', html)

    def test_cover_display_persists_and_omitted_values_are_preserved(self):
        form = GalleryForm(dict(self.data, cover_height="fullscreen", cover_fit="contain", cover_zoom=175), photographer=self.owner)
        self.assertTrue(form.is_valid(), form.errors)
        gallery = form.save()
        gallery.refresh_from_db()
        self.assertEqual((gallery.cover_height, gallery.cover_fit, gallery.cover_zoom), ("fullscreen", "contain", 175))
        form = GalleryForm(self.data, instance=gallery, photographer=self.owner)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        gallery.refresh_from_db()
        self.assertEqual((gallery.cover_height, gallery.cover_fit), ("fullscreen", "contain"))
        self.assertEqual(Gallery(photographer=self.owner).cover_height, "immersive")

    def test_invalid_cover_display_is_rejected(self):
        for key, value in (("cover_height", "200vh"), ("cover_fit", "invalid")):
            form = GalleryForm(dict(self.data, **{key: value}), photographer=self.owner)
            self.assertFalse(form.is_valid())
            self.assertIn(key, form.errors)

    def test_editorial_designs_render_cover_display_with_or_without_cover(self):
        from .test_tiled_watermarks import gallery_context, DESIGNS
        for design in DESIGNS:
            for height in ("compact", "immersive", "fullscreen"):
                context = gallery_context()
                context["gallery"].cover_height = height
                context["gallery"].cover_fit = "contain"
                html = render_to_string(f"galleries/designs/{design}.html", context)
                if design == "cinematic":
                    self.assertNotIn("data-cover-height=", html)
                else:
                    self.assertIn(f'data-cover-height="{height}"', html)
                    self.assertIn('data-cover-fit="contain"', html)

    def test_cover_display_picker_uses_bound_form_values(self):
        form = GalleryForm(dict(self.data, cover_height="compact", cover_fit="contain"), photographer=self.owner)
        self.assertTrue(form.is_valid(), form.errors)
        html = render_to_string("photographer_workspace/galleries/components/cover_display.html", {"form": form})
        self.assertIn('name="cover_height" value="compact" checked', html)
        self.assertIn('name="cover_fit" value="contain" checked', html)

    def test_sqlite_cover_migration_preserves_assignment_recovery_triggers(self):
        from django.db import connection
        if connection.vendor != "sqlite":
            self.skipTest("SQLite table-rebuild regression")
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT name, sql FROM sqlite_master WHERE type = 'trigger' "
                "AND name IN (%s, %s, %s)",
                ["lp_assignment_dirty_gallery_insert",
                 "lp_assignment_dirty_gallery_update",
                 "lp_assignment_dirty_gallery_delete"],
            )
            triggers = dict(cursor.fetchall())
        self.assertEqual(len(triggers), 3)
        for definition in triggers.values():
            self.assertIn(Gallery._meta.db_table, definition)
