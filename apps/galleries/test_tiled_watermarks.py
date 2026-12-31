"""Tiled display-watermark contracts for all four gallery designs."""
import os
import re
from pathlib import Path
from types import SimpleNamespace
from unittest import skipUnless
from uuid import uuid4
from urllib.parse import urlparse

from django.conf import settings
from django.template.loader import render_to_string
from django.test import SimpleTestCase
from django.urls import reverse
from playwright.sync_api import sync_playwright, expect

DESIGNS = ['standard_filterable', 'story', 'masonry', 'cinematic']


def gallery_context(watermark='preview'):
    return {
        'gallery': SimpleNamespace(pk=1, name='Watermark test', public_id=uuid4(), photographer='Studio', description='', cover_image=None, event_date=None, story_title='Our story'),
        'gallery_brand': 'Magdalene Golomeke',
        'gallery_settings': SimpleNamespace(accent_color='#c51b48', watermark_position='bottom_right'),
        'permissions': SimpleNamespace(watermark=watermark),
        'photos': [SimpleNamespace(pk=1, delivery_url='/photo.svg', is_client_favorite=False, client_filter_categories='')],
        'albums': [],
    }


class TiledWatermarkTemplateTests(SimpleTestCase):
    def test_preview_never_falls_back_to_favorites_toolbar(self):
        from django.core.paginator import Paginator
        context = gallery_context()
        page = Paginator(context['photos'], 20).page(1)
        context.update(is_photographer_preview=True, can_favorite=True,
                       gallery_filters_enabled=True, photo_page=page)
        for design in DESIGNS:
            with self.subTest(design=design):
                html = render_to_string(f'galleries/designs/{design}.html', context)
                self.assertEqual(html.count('data-engagement-toolbar'), 1)
                self.assertEqual(html.count('data-select-slot'), 1)
                self.assertNotIn('data-show-favorites', html)
                self.assertNotIn('data-browser-favorites', html)
                self.assertNotIn('data-grid-density', html)

    def test_watermarks_prefer_business_name_across_client_surfaces(self):
        context = gallery_context()
        context['gallery'].photographer = SimpleNamespace(
            business_name='Golden Light Photography', display_name='Samuel Golomeke')
        context.update(semantic_search_available=True, search_query='portraits', back_url='/gallery/')
        templates = [f'galleries/designs/{design}.html' for design in DESIGNS]
        templates += ['galleries/semantic_results.html', 'galleries/components/semantic_search.html',
                      'galleries/components/photo_viewer.html']
        for template in templates:
            with self.subTest(template=template):
                html = render_to_string(template, context)
                labels = re.findall(r'data-watermark-label="([^"]*)"', html)
                self.assertTrue(labels)
                self.assertTrue(all(label == 'Golden Light Photography' for label in labels))

    def test_watermark_falls_back_to_photographer_name(self):
        context = gallery_context()
        context['gallery'].photographer = SimpleNamespace(
            business_name='', display_name='Samuel Golomeke')
        html = render_to_string('galleries/components/tiled_watermark.html', context)
        self.assertIn('data-watermark-label="Samuel Golomeke"', html)

    def test_client_pages_include_lumispixel_tab_branding(self):
        context = gallery_context()
        context['gallery'].visibility = 'public'
        context['gallery'].sharing_preferences = SimpleNamespace(show_title=True)
        context.update(search_query='baby portraits', back_url='/gallery/', can_share_gallery=True,
                       stable_gallery_url='https://gallery.example.test/')
        templates = [f'galleries/designs/{design}.html' for design in DESIGNS]
        templates.append('galleries/semantic_results.html')
        for template in templates:
            with self.subTest(template=template):
                html = render_to_string(template, context)
                title = re.search(r'<title>(.*?)</title>', html).group(1)
                self.assertIn('Watermark test | Magdalene Golomeke | LumisPixel', title)
                self.assertRegex(html, r'<link rel="icon"[^>]+img/lumis_favicon_v1(?:\.[0-9a-f]{12})?\.png')
                if template.endswith('semantic_results.html'):
                    self.assertTrue(title.startswith('Search results · '))

    def test_tab_title_respects_visibility_and_title_preferences(self):
        for design in DESIGNS:
            for visibility, share, title in [('private', True, True), ('password', True, True),
                                             ('public', False, True), ('public', True, False)]:
                with self.subTest(design=design, visibility=visibility, share=share, title=title):
                    context = gallery_context()
                    context['gallery'].visibility = visibility
                    context['gallery'].sharing_preferences = SimpleNamespace(show_title=title)
                    context.update(can_share_gallery=share, stable_gallery_url='https://gallery.example.test/')
                    html = render_to_string(f'galleries/designs/{design}.html', context)
                    self.assertEqual(re.search(r'<title>(.*?)</title>', html).group(1),
                                     'LumisPixel Gallery | Magdalene Golomeke | LumisPixel')

    def test_all_designs_share_grid_and_lightbox_watermarks(self):
        for design in DESIGNS:
            with self.subTest(design=design):
                html = render_to_string(f'galleries/designs/{design}.html', gallery_context())
                self.assertRegex(html, r'client_gallery_watermark(?:\.[0-9a-f]{12})?\.js')
                self.assertRegex(html, r'client_gallery_watermark(?:\.[0-9a-f]{12})?\.css')
                self.assertEqual(html.count('data-gallery-watermark '), 2)
                self.assertNotIn('class="lp-client-photo__watermark"', html)

    def test_all_four_designs_share_top_ten_search_controls(self):
        context = gallery_context()
        context['semantic_search_available'] = True
        for design in DESIGNS:
            with self.subTest(design=design):
                html = render_to_string(f'galleries/designs/{design}.html', context)
                self.assertEqual(html.count('data-semantic-view-all'), 1)
                self.assertIn('data-semantic-results', html)
                self.assertIn('data-semantic-client-form', html)

    def test_watermark_none_removes_all_overlays(self):
        for design in DESIGNS:
            with self.subTest(design=design):
                html = render_to_string(f'galleries/designs/{design}.html', gallery_context('none'))
                self.assertNotIn('data-gallery-watermark ', html)

    def test_masonry_toolbar_hides_unavailable_actions(self):
        context = gallery_context()
        html = render_to_string('galleries/components/masonry_toolbar.html', context)
        self.assertNotIn('data-show-favorites', html)
        self.assertNotIn('data-qr-open', html)
        self.assertNotIn('Download Gallery', html)
        self.assertIn('aria-label="Grid columns"', html)

    def test_brand_is_escaped_and_not_repeated_for_screen_readers(self):
        context = gallery_context()
        context['gallery_brand'] = '\"><script>alert(1)</script> & Studio'
        html = render_to_string('galleries/components/tiled_watermark.html', context)
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('aria-hidden="true"', html)


with sync_playwright() as _playwright:
    HAS_CHROMIUM = Path(_playwright.chromium.executable_path).exists()


@skipUnless(HAS_CHROMIUM or os.getenv('REQUIRE_CLIENT_SEARCH_BROWSER') == '1', 'Requires Playwright Chromium')
class TiledWatermarkBrowserTests(SimpleTestCase):
    def setUp(self):
        self.playwright = sync_playwright().start()
        self.addCleanup(self.playwright.stop)
        self.browser = self.playwright.chromium.launch()
        self.addCleanup(self.browser.close)
        self.page = self.browser.new_page()
        self.page.set_default_timeout(7000)
        self.html = ''
        self.page.route('https://gallery.example.test/**', self.serve)

    def serve(self, route):
        path = urlparse(route.request.url).path
        if path.startswith('/static/'):
            file = settings.BASE_DIR / 'static' / path.removeprefix('/static/')
            if file.is_file():
                mime = {'.css': 'text/css', '.svg': 'image/svg+xml'}.get(file.suffix, 'application/javascript')
                route.fulfill(body=file.read_bytes(), content_type=mime)
            else:
                route.abort()
        elif path == '/photo.svg':
            route.fulfill(content_type='image/svg+xml', body='<svg xmlns="http://www.w3.org/2000/svg" width="800" height="1000"><rect width="800" height="1000" fill="#526477"/></svg>')
        else:
            route.fulfill(body=self.html, content_type='text/html; charset=utf-8')

    def test_tiles_cover_each_photo_without_blocking_preview(self):
        for design in DESIGNS:
            for width in [1440, 390]:
                with self.subTest(design=design, width=width):
                    self.html = render_to_string(f'galleries/designs/{design}.html', gallery_context())
                    self.page.set_viewport_size({'width': width, 'height': 900})
                    self.page.goto('https://gallery.example.test/')
                    if design == 'cinematic':
                        self.page.locator('[data-open-gallery][data-filter="all"]:not([data-favorites-only])').first.click()
                    media = self.page.locator('[data-client-photo] a').first
                    overlay = media.locator('[data-gallery-watermark]')
                    expect(overlay).to_have_css('pointer-events', 'none')
                    expect(overlay).to_have_css('background-repeat', 'repeat')
                    self.assertIn('data:image/svg+xml', overlay.evaluate('el => el.style.backgroundImage'))
                    # The repeated background must fill its media parent, not the page.
                    expect(overlay).to_be_visible()
                    bounds = overlay.bounding_box()
                    parent = media.bounding_box()
                    self.assertAlmostEqual(bounds['width'], parent['width'], delta=1)
                    self.assertAlmostEqual(bounds['height'], parent['height'], delta=1)
                    media.hover(position={'x': 5, 'y': 5})
                    self.page.get_by_role('button', name='View photo full screen', exact=True).click()
                    dialog = self.page.locator('[data-photo-lightbox]')
                    expect(dialog).to_be_visible()
                    expect(dialog.locator('[data-gallery-watermark]')).to_be_visible()
                    self.page.get_by_role('button', name='Close full view', exact=True).click()
                    expect(dialog).not_to_be_visible()

    def test_workspace_preview_reactions_are_local(self):
        requests = []

        def track(request):
            if request.method != 'GET' or request.resource_type in ('xhr', 'fetch'):
                requests.append(request.url)

        self.page.on('request', track)
        for design in DESIGNS:
            for width in (390, 1440):
                with self.subTest(design=design, width=width):
                    context = gallery_context()
                    context.update(
                        is_photographer_preview=True, gallery_filters_enabled=True,
                        can_favorite=True, can_comment=True, can_download=True,
                        preview_share=True, preview_batch=True,
                        photo_page={'engagement': {
                            'totals': [('views', 'Views', 17)],
                            'activities': [('views', 'Viewed', 0), ('favorites', 'Favorites', 0)],
                        }},
                    )
                    context['gallery'].visibility = 'public'
                    context['photos'][0].thumbnail_url = '/photo.svg'
                    self.html = render_to_string(f'galleries/designs/{design}.html', context)
                    self.page.set_viewport_size({'width': width, 'height': 900})
                    self.page.goto('https://gallery.example.test/')
                    if design == 'cinematic':
                        self.page.locator('[data-open-gallery][data-filter="all"]:not([data-favorites-only])').first.click()
                    toolbar = self.page.locator('[data-engagement-toolbar]')
                    expect(toolbar).to_have_count(1)
                    expect(toolbar.locator('[data-select-slot] .lp-pick-start')).to_be_visible()
                    expect(toolbar.locator('[data-le-panel=engagement]')).to_be_visible()
                    expect(toolbar.locator('[data-le-panel=activities]')).to_be_visible()
                    card = self.page.locator('[data-client-photo]').first
                    expect(card.locator('.lp-photo-control')).to_have_count(5)
                    expect(self.page.locator('[data-view-url],[data-photo-export],[data-photo-panel]')).to_have_count(0)
                    card.locator('[data-preview-favorite] button').click()
                    expect(card.locator('[data-favorite-count]')).to_have_text('1')
                    card.locator('[data-photo-download]:visible').click()
                    card.locator('[data-comment-toggle]').click()
                    viewer = self.page.locator('[data-preview-viewer]')
                    viewer.locator('textarea').fill('Local only')
                    viewer.locator('[data-preview-comment] button').click()
                    expect(viewer.locator('[data-comment-thread]')).to_contain_text('Local only')
                    viewer.locator('[data-viewer-comments-close]').click()
                    viewer.locator('[data-viewer-share]').click()
                    self.page.locator('[data-preview-sheet] [value=share]').click()
                    viewer.locator('[data-photo-lightbox-close]').click()
                    expect(self.page.locator('[data-total=views]')).to_have_text('17')
                    expect(self.page.locator('[data-mine=favorites]')).to_have_text('1')
                    self.assertEqual(requests, [])

    def test_unified_reaction_dock_contrast_and_accessibility(self):
        for design in DESIGNS:
            for width in [1440, 390]:
                with self.subTest(design=design, width=width):
                    context = gallery_context(watermark='none')
                    context.update(can_favorite=True, can_comment=True, can_download=True,
                                   can_download_originals=True, access_token='viewer-test-token')
                    photo = context['photos'][0]
                    photo.thumbnail_url = '/photo.svg'
                    photo.client_favorite_count = 12
                    photo.client_download_count = 8
                    photo.client_comment_list = []
                    photo.client_view_count = 17
                    photo.is_client_favorite = True
                    self.html = render_to_string(f'galleries/designs/{design}.html', context)
                    self.page.set_viewport_size({'width': width, 'height': 900})
                    self.page.goto('https://gallery.example.test/')
                    if design == 'cinematic':
                        self.page.locator('[data-open-gallery][data-filter="all"]:not([data-favorites-only])').first.click()
                    card = self.page.locator('[data-client-photo]').first
                    if width == 390:
                        dense = self.page.locator('[data-mobile-columns="3"]')
                        if dense.count() and dense.first.is_visible():
                            dense.first.click()
                    card.scroll_into_view_if_needed()
                    dock = card.locator('.lp-photo-actions')
                    self.page.mouse.move(0, 0)
                    expect(dock).to_have_css('opacity', '1')
                    expect(dock).to_have_css('pointer-events', 'auto')
                    expect(dock).to_have_css('flex-direction', 'row')
                    background = 'rgb(232, 237, 243)'
                    ink = 'rgb(72, 72, 79)' if width <= 768 else 'rgb(36, 36, 41)'
                    for hovered in (False, True):
                        if hovered:
                            card.hover(position={'x': 5, 'y': 5})
                        expect(dock).to_have_css('background-color', background)
                        self.assertIn('rgb(213, 221, 231)', dock.evaluate('el => getComputedStyle(el).boxShadow'))
                        image = card.locator('a > img').first.bounding_box()
                        panel = dock.bounding_box()
                        self.assertAlmostEqual(panel['height'], 34 if width <= 768 else 44, delta=1)
                        self.assertAlmostEqual(panel['y'], image['y'] + image['height'], delta=1)
                        self.assertAlmostEqual(panel['x'], image['x'], delta=1)
                        self.assertAlmostEqual(panel['width'], image['width'], delta=1)
                        self.assertTrue(dock.evaluate('el => el.scrollWidth <= el.clientWidth'))
                    expect(dock.locator('[data-photo-download][hidden]')).to_be_hidden()
                    expect(dock.locator('[data-favorite-icon]')).to_have_css('fill', 'rgb(243, 63, 118)')
                    counts = dict(favorite='12', download='8', share='0', comment='0', view='17')
                    expect(dock.locator('.lp-photo-control')).to_have_count(len(counts))
                    for key, value in counts.items():
                        count = dock.locator(f'[data-{key}-count]')
                        expect(count).to_have_text(value)
                        expect(count).to_have_css('color', ink)
                        control = count.locator('..')
                        expect(control.locator('svg')).to_have_css('width', '13px' if width <= 768 else '18px')
                        expect(count).to_have_css('font-size', '10px' if width <= 768 else '12px')
                        self.assertGreaterEqual(control.bounding_box()['height'], 44)
                        expect(control).to_have_css('row-gap', '2px' if width <= 768 else (
                            '5px' if panel['width'] >= 260 else '3px'))
                        direction = 'row' if width >= 769 and panel['width'] >= 260 else 'column'
                        expect(control).to_have_css('flex-direction', direction)
                    view = dock.get_by_role('button', name='View photo full screen', exact=True)
                    view.focus()
                    self.page.keyboard.press('Shift+Tab')
                    self.page.keyboard.press('Tab')
                    view.scroll_into_view_if_needed()
                    self.assertTrue(view.evaluate('el => document.activeElement === el'))
                    expect(view).to_have_css('outline-style', 'solid')
                    self.page.keyboard.press('Enter')
                    expect(self.page.locator('[data-photo-lightbox]')).to_be_visible()

    def test_photo_viewer_sizes_comments_and_restored_forms(self):
        for design in DESIGNS:
            for width in [1440, 390]:
                with self.subTest(design=design, width=width):
                    context = gallery_context()
                    context.update(can_favorite=True, can_comment=True, can_download=True,
                                   access_token='viewer-test-token')
                    photo = context['photos'][0]
                    photo.client_favorite_count = 12
                    photo.client_download_count = 8
                    photo.client_comment_list = []
                    self.html = render_to_string(f'galleries/designs/{design}.html', context)
                    self.page.set_viewport_size({'width': width, 'height': 900})
                    self.page.goto('https://gallery.example.test/')
                    if design == 'cinematic':
                        self.page.locator('[data-open-gallery][data-filter="all"]:not([data-favorites-only])').first.click()
                    self.page.locator('[data-client-photo] > a').click(position={'x': 10, 'y': 10})
                    dialog = self.page.locator('.lp-viewer')
                    expect(dialog).to_be_visible()
                    expect(dialog.locator('[data-viewer-favorite-count]')).to_have_text('12')
                    expect(dialog.locator('[data-viewer-comment-count]')).to_have_text('0')
                    expect(dialog.locator('.lp-viewer__comments')).not_to_be_visible()
                    dialog.locator('.lp-viewer-download-menu summary').click()
                    selector = dialog.get_by_label('Download size')
                    for size in ['Small', 'Medium', 'Large']:
                        selector.select_option(size.lower())
                        expect(selector).to_have_value(size.lower())
                        expect(dialog.locator('[data-viewer-download]')).to_have_attribute('href', re.compile('size=' + size.lower()))
                        expect(dialog.locator('[data-viewer-download]')).to_have_text('Download ' + size)
                    selector.focus()
                    selector.press('ArrowUp')
                    expect(selector).to_have_value('medium')
                    expect(dialog.locator('[data-viewer-download]')).to_have_text('Download Medium')
                    for toolbar_tag in ['header', 'footer']:
                        toolbar = dialog.locator(f'{toolbar_tag}.lp-viewer__toolbar')
                        expect(toolbar).to_have_count(1)
                        self.assertLessEqual(toolbar.evaluate('el => el.scrollWidth'), width)
                    if width == 1440:
                        self.assertEqual(dialog.locator('[data-viewer-comments]').bounding_box()['height'], 44)
                        expect(dialog.locator('[data-viewer-comments] svg')).to_have_css('width', '18px')
                    self.page.route('**/comment/', lambda route: route.fulfill(json={
                        'comment_count': 1, 'comment': {'id': 21, 'author': 'Test client', 'body': 'Beautiful moment'}}))
                    self.page.route('**/favorite/', lambda route: route.fulfill(json={'favorited': True, 'favorite_count': 13}))
                    dialog.locator('[data-viewer-favorite]').click()
                    expect(dialog.locator('[data-viewer-favorite-count]')).to_have_text('13')
                    dialog.locator('[data-viewer-comments]').click()
                    expect(dialog.locator('textarea')).to_be_focused()
                    self.assertEqual(dialog.locator('[data-comment-form]').count(), 1)
                    dialog.locator('textarea').fill('Beautiful moment')
                    dialog.locator('[data-comment-form] button[type="submit"]').click()
                    expect(dialog.locator('[data-viewer-comment-count]')).to_have_text('1')
                    expect(dialog.locator('[data-comment-thread]')).to_contain_text('Beautiful moment')
                    dialog.get_by_role('button', name='Close comments', exact=True).click()
                    expect(dialog.locator('.lp-viewer__comments')).not_to_be_visible()
                    dialog.get_by_role('button', name='Close full view', exact=True).click()
                    self.assertEqual(self.page.locator('[data-client-photo] [data-comment-form]').count(), 1)

    def test_dedicated_results_page_reuses_photo_interactions(self):
        context = gallery_context()
        context.update(can_favorite=True, can_comment=True, can_download=True,
                       access_token='results-test-token', search_query='people dancing', back_url='/original-gallery/')
        context['photos'].append(SimpleNamespace(pk=2, delivery_url='/photo.svg', is_client_favorite=False, client_filter_categories=''))
        for photo in context['photos']:
            photo.client_favorite_count = 0
            photo.client_download_count = 0
            photo.client_comment_list = []
        self.page.route('**/favorite/', lambda route: route.fulfill(json={'favorited': True, 'favorite_count': 1}))
        self.page.route('**/comment/', lambda route: route.fulfill(json={'comment_count': 1, 'comment': {'id': 1, 'author': 'Test client', 'body': 'A great moment'}}))
        self.page.route('**/download/**', lambda route: route.fulfill(headers={'Content-Disposition': 'attachment; filename="medium.jpg"'}, body='download fixture'))
        for width in [1440, 390]:
            self.page.set_viewport_size({'width': width, 'height': 900})
            self.html = render_to_string('galleries/semantic_results.html', context)
            self.page.goto('https://gallery.example.test/')
            expect(self.page.get_by_role('heading', name='Your moments, found.', exact=True)).to_be_visible()
            hero = self.page.locator('.lp-search-hero').bounding_box()
            grid = self.page.locator('[data-photo-grid]').bounding_box()
            self.assertAlmostEqual(hero['x'], grid['x'], delta=1)
            self.assertAlmostEqual(hero['x'] + hero['width'], grid['x'] + grid['width'], delta=1)
            heading_size = self.page.locator('.lp-search-hero h1').evaluate('el => parseFloat(getComputedStyle(el).fontSize)')
            self.assertLessEqual(heading_size, 30)

            query = self.page.get_by_role('searchbox', name='Refine your search')
            expect(query).to_have_value('people dancing')
            query.focus()
            query.press('Tab')
            expect(self.page.get_by_role('button', name='Search photos', exact=True)).to_be_focused()
            self.assertEqual(self.page.locator('.lp-search-hero__art').get_attribute('aria-hidden'), 'true')
            query.fill('birthday cake')
            query.press('Enter')
            self.page.wait_for_url('**/?q=birthday+cake')
            self.page.goto('https://gallery.example.test/')
            self.assertEqual(self.page.locator('[data-result-rank]').evaluate_all('cards => cards.map(card => card.dataset.resultRank)'), ['1', '2'])
            self.assertLessEqual(self.page.evaluate('document.documentElement.scrollWidth'), width)
            card = self.page.locator('[data-result-rank]').first
            actions = card.locator('.sf-photo__actions')
            if width == 1440:
                self.page.mouse.move(0, 0)
                expect(actions).to_have_css('opacity', '1')
            card.hover()
            expect(actions).to_have_css('opacity', '1')
            expect(actions).to_be_visible()
            for control in ['[data-favorite-form] button', '[data-comment-toggle]', 'a[data-photo-download]', '[data-full-view]']:
                button = actions.locator(control).first
                expect(button).to_be_visible()
                bounds = button.bounding_box()
                self.assertGreaterEqual(bounds['width'], 44)
                self.assertGreaterEqual(bounds['height'], 44)
                icon = button.locator('svg').first
                expect(icon).to_have_css('width', '13px' if width <= 768 else '18px')
                expect(icon).to_have_css('padding-top', '0px')
            card.locator('[data-full-view]').focus()
            expect(actions).to_have_css('opacity', '1')
            self.page.locator('[data-client-photo] > a').first.click(position={'x': 10, 'y': 10})
            viewer = self.page.locator('.lp-viewer')
            viewer.locator('[data-viewer-favorite]').click()
            expect(viewer.locator('[data-viewer-favorite-count]')).to_have_text('1')
            viewer.locator('[data-viewer-comments]').click()
            viewer.locator('textarea').fill('A great moment')
            viewer.locator('[data-comment-form] button[type="submit"]').click()
            expect(viewer.locator('[data-viewer-comment-count]')).to_have_text('1')
            viewer.locator('.lp-viewer-download-menu summary').click()
            viewer.get_by_label('Download size').select_option('medium')
            with self.page.expect_download() as download:
                viewer.locator('[data-viewer-download]').click()
            self.assertEqual(download.value.suggested_filename, 'medium.jpg')
            viewer.get_by_role('button', name='Close full view', exact=True).click()
            expect(self.page.locator('#photo-1 [data-comment-form]')).to_have_count(1)

    def test_cover_position_keyboard_drag_and_live_preview(self):
        from apps.accounts.models import PhotographerProfile
        from .forms import GalleryForm
        form = GalleryForm(photographer=PhotographerProfile(pk=999))
        controls = render_to_string('photographer_workspace/galleries/cover_position.html', {'form': form})
        self.html = ('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<style>[data-cover-drop]{position:relative;width:100%;height:180px}body{margin:12px}</style>'
            '<link rel="stylesheet" href="/static/css/gallery_cover_position.css">'
            '<div class="lp-gallery-create__cover" data-cover-drop><img data-cover-preview src="/photo.svg"></div>' + controls +
            '<div class="lp-gallery-create__preview-cover" data-gallery-preview-cover><img src="/photo.svg" width="160" height="100"></div>'
            '<script src="/static/js/gallery_cover_position.js" defer></script>')
        for width in [1000, 390]:
            self.page.set_viewport_size({'width': width, 'height': 900})
            self.page.goto('https://gallery.example.test/')
            zoom = self.page.get_by_role('slider', name='Zoom', exact=True)
            zoom.focus(); zoom.press('End')
            expect(zoom).to_have_value('300')
            expect(self.page.locator('[data-cover-zoom-value]')).to_have_text('300%')
            expect(self.page.locator('[data-gallery-preview-cover]')).to_have_css('overflow', 'hidden')
            self.page.get_by_role('button', name='Move image left', exact=True).click()
            expect(self.page.locator('[name=cover_position_x]')).to_have_value('52')
            self.page.get_by_role('button', name='Move image up', exact=True).click()
            expect(self.page.locator('[name=cover_position_y]')).to_have_value('52')
            crop = self.page.locator('[data-cover-drop]').bounding_box()
            image_bounds = self.page.locator('[data-cover-preview]').bounding_box()
            self.assertAlmostEqual(image_bounds['height'], crop['height'] * 3, delta=1)
            expect(self.page.locator('[data-cover-drop]')).to_have_css('overflow', 'hidden')
            self.page.get_by_role('button', name='Center image', exact=True).click()
            image = self.page.locator('[data-cover-preview]')
            box = self.page.locator('[data-cover-drop]').bounding_box()
            self.page.mouse.move(box['x'] + box['width']/2, box['y'] + 70)
            self.page.mouse.down(); self.page.mouse.move(box['x'] + box['width']/2, box['y'] + 120)
            self.page.mouse.up()
            self.assertLess(int(self.page.locator('[name=cover_position_y]').input_value()), 50)
            self.page.get_by_role('button', name='Center image', exact=True).click()
            expect(image).to_have_css('object-position', '50% 50%')
            self.page.get_by_role('button', name='Reset framing', exact=True).click()
            expect(zoom).to_have_value('100')
            self.assertLessEqual(self.page.evaluate('document.documentElement.scrollWidth'), width)

    def test_live_preview_crop_changes_with_position_zoom_and_replacement(self):
        from urllib.parse import quote
        from apps.accounts.models import PhotographerProfile
        from .forms import GalleryForm
        controls = render_to_string('photographer_workspace/galleries/cover_position.html',
            {'form': GalleryForm(photographer=PhotographerProfile(pk=999))})
        display = render_to_string('photographer_workspace/galleries/components/cover_display.html',
            {'form': GalleryForm(photographer=PhotographerProfile(pk=999))})
        svg = '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="1000"><rect width="800" height="1000" fill="red"/><rect y="200" width="800" height="200" fill="blue"/><rect y="400" width="800" height="200" fill="green"/><rect y="600" width="800" height="200" fill="yellow"/><rect x="400" width="40" height="1000" fill="purple"/></svg>'
        source = 'data:image/svg+xml,' + quote(svg)
        preview_html = render_to_string('photographer_workspace/galleries/components/live_preview.html', {
            'preview_title_id': 'test-live-preview',
            'form': GalleryForm(photographer=PhotographerProfile(pk=999)),
            # The view resolves and authorizes the persisted cover before rendering.
            'current_cover_url': source,
            'gallery': SimpleNamespace(event_date=None,
                get_visibility_display='Private', get_status_display='Draft'),
        })
        for mode in ['', 'lp-gallery-edit-modern']:
            self.html = ('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">'
                '<link rel="stylesheet" href="/static/css/workspace_design_system.css">'
                '<link rel="stylesheet" href="/static/css/photographer_workspace.css">'
                '<link rel="stylesheet" href="/static/css/gallery_cover_position.css">'
                '<link rel="stylesheet" href="/static/css/photographer_gallery_create.css">'
                '<link rel="stylesheet" href="/static/css/photographer_gallery_create_refine.css">'
                '<link rel="stylesheet" href="/static/css/gallery_live_preview.css">'
                '<style>.fixture{max-width:700px;margin:auto}.lp-gallery-create__preview{width:280px}</style>'
                '<div class="fixture lp-gallery-create-modern ' + mode + '">'
                '<section class="lp-cover-editor lp-gallery-client-experience"><div class="lp-cover-editor__body">'
                '<div class="lp-gallery-create__cover" data-cover-drop><img data-cover-preview src="' + source + '"></div>'
                + controls + display + '</div></section>' + preview_html + '</div>'
                '<script src="/static/js/gallery_cover_position.js" defer></script>')
            for width in [1440, 390]:
                self.page.set_viewport_size({'width': width, 'height': 1100})
                self.page.goto('https://gallery.example.test/')
                preview = self.page.locator('[data-gallery-preview-cover]')
                thumbnail = preview.locator('img')
                crop = self.page.locator('[data-cover-drop]')
                crop_image = crop.locator('[data-cover-preview]')
                expect(thumbnail).to_have_css('position', 'absolute')
                bounds = preview.bounding_box()
                expect(preview).to_have_attribute('data-cover-height', 'immersive')
                immersive = .9 if width < 768 else .8
                expected = width / (1100 * immersive) if mode else 20 / 9
                self.assertAlmostEqual(bounds['width'] / bounds['height'], expected, delta=.03)
                for preset, ratio in [('compact', 160 / 40.5), ('fullscreen', 16 / 9), ('immersive', 20 / 9)]:
                    self.page.locator(f'[name=cover_height][value={preset}]').check()
                    expect(preview).to_have_attribute('data-cover-height', preset)
                    bounds = preview.bounding_box()
                    if mode:
                        ratio = width / (1100 * dict(compact=.45, fullscreen=1, immersive=immersive)[preset])
                    self.assertAlmostEqual(bounds['width'] / bounds['height'], ratio, delta=.03)
                portrait = mode and width < 768
                position = '52% 50%' if portrait else '50% 52%'
                initial = preview.screenshot()
                self.page.get_by_role('button', name='Move image left' if portrait else 'Move image up', exact=True).click()
                expect(thumbnail).to_have_css('object-position', position)
                self.assertNotEqual(initial, preview.screenshot())
                self.page.get_by_role('button', name='Zoom in', exact=True).click()
                expect(thumbnail).to_have_css('transform', 'matrix(1.1, 0, 0, 1.1, 0, 0)')
                self.assertNotEqual(initial, preview.screenshot())
                self.page.locator('[name=cover_fit][value=contain]').check()
                for container, image in [(preview, thumbnail), (crop, crop_image)]:
                    expect(container).to_have_attribute('data-cover-fit', 'contain')
                    expect(image).to_have_css('object-fit', 'contain')
                    expect(image).to_have_css('object-position', '50% 50%')
                    expect(image).to_have_css('transform', 'none')
                expect(self.page.get_by_role('slider', name='Zoom', exact=True)).to_be_disabled()
                self.page.locator('[name=cover_fit][value=cover]').check()
                for container, image in [(preview, thumbnail), (crop, crop_image)]:
                    expect(container).to_have_attribute('data-cover-fit', 'cover')
                    expect(image).to_have_css('object-fit', 'cover')
                    expect(image).to_have_css('object-position', position)
                    expect(image).to_have_css('transform', 'matrix(1.1, 0, 0, 1.1, 0, 0)')
                expect(self.page.get_by_role('slider', name='Zoom', exact=True)).to_be_enabled()
                self.page.evaluate("""source => {
                    document.querySelector('[data-gallery-preview-cover]').replaceChildren();
                    document.dispatchEvent(new CustomEvent('gallery:cover-preview', {detail:{url:source}}));
                }""", source)
                expect(preview.locator('img')).to_have_css('object-position', position)
                expect(preview.locator('img')).to_have_css('transform', 'matrix(1.1, 0, 0, 1.1, 0, 0)')
                self.page.get_by_role('button', name='Reset framing', exact=True).click()
                expect(preview.locator('img')).to_have_css('object-position', '50% 50%')
                expect(preview.locator('img')).to_have_css('transform', 'matrix(1, 0, 0, 1, 0, 0)')
                expect(self.page.locator('[name=cover_position_x]')).to_have_value('50')
                expect(self.page.locator('[name=cover_position_y]')).to_have_value('50')
                expect(self.page.get_by_role('slider', name='Zoom', exact=True)).to_have_value('100')
                # PNG encodings and fractional-pixel rasterization can differ after
                # scrolling/replacing an image. Compare decoded pixels, with a
                # small edge tolerance, alongside the exact framing assertions.
                from io import BytesIO
                from PIL import Image, ImageChops, ImageStat
                before = Image.open(BytesIO(initial)).convert('RGB')
                after = Image.open(BytesIO(preview.screenshot())).convert('RGB')
                self.assertEqual(before.size, after.size)
                difference = ImageChops.difference(before, after)
                self.assertLessEqual(max(ImageStat.Stat(difference).mean), 1.0)
                changed = sum(1 for pixel in difference.getdata() if max(pixel) > 8)
                self.assertLessEqual(changed / (before.width * before.height), .01)

    def test_edit_gallery_navigation_protects_drafts(self):
        self.html = (
            '<!doctype html><link rel="stylesheet" href="/static/css/gallery_save_bar.css">'
            + render_to_string('photographer_workspace/galleries/leave_dialog.html')
            + '<a href="/workspace">Workspace</a><form id="gallery-form" data-gallery-edit-form>'
            '<input name="name" value="Saved"><a href="#details">Details</a><section id="details"></section>'
            + render_to_string('photographer_workspace/galleries/save_bar.html', {'gallery': SimpleNamespace(pk=2)})
            + '</form><script defer src="/static/js/gallery_save_bar.js"></script>'
        )
        page = self.page
        native = []
        page.on('dialog', lambda popup: (native.append(popup.type), popup.dismiss()))
        for width in (320, 1440):
            page.set_viewport_size({'width': width, 'height': 780})
            page.goto('https://gallery.example.test/')
            field = page.locator('input')
            field.fill('Changed')
            page.get_by_text('Details', exact=True).click()
            self.assertTrue(page.url.endswith('#details'))
            modal = page.locator('dialog')
            expect(modal).to_be_hidden()
            page.get_by_text('Workspace').click()
            expect(modal.get_by_text('Keep editing')).to_be_focused()
            modal.get_by_text('Keep editing').click()
            expect(field).to_have_value('Changed')
            self.assertTrue(page.evaluate("!dispatchEvent(new Event('beforeunload',{cancelable:true}))"))
            page.get_by_text('Discard', exact=True).click()
            expect(modal).to_be_visible()
            page.keyboard.press('Escape')
            expect(field).to_have_value('Changed')
            page.get_by_text('Workspace').click()
            modal.get_by_text('Discard changes').click()
            page.wait_for_url('https://gallery.example.test/workspace')
            expect(field).to_have_value('Saved')
        self.assertEqual(native, [])

    def test_permission_density_preview_reset_and_no_auto_save(self):
        from .models import GalleryPermission
        context = gallery_context()
        context['gallery'].photographer = SimpleNamespace(business_name='Golden Studio', display_name='Samuel')
        from apps.social_previews.watermarks import DEFAULTS, POSITIONS, SIZES, STYLES

        context['gallery'].visibility = 'private'
        policy = GalleryPermission(watermark_density=4, share_gallery=True)
        context.update(gallery_permissions=policy, policy=policy, editable=True,
                       watermark_options=GalleryPermission.Watermark.choices,
                       social_styles=STYLES, social_options=DEFAULTS, social_positions=POSITIONS,
                       social_sizes=SIZES, stable_gallery_url='https://gallery.example.test/')
        context['permission_groups'] = [
            {'title': 'Downloads', 'items': [('download_images', 'Download photos', 'download', True),
                                             ('download_originals', 'Original files', 'file-earmark', False)]},
            {'title': 'Client feedback', 'items': [('favorite_photos', 'Favorite photos', 'heart', True),
                                                    ('comment', 'Comments', 'chat', False)]},
        ]
        html = render_to_string('photographer_workspace/galleries/client_access.html', context)
        self.html = '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">' + html
        posts = []
        self.page.on('request', lambda request: posts.append(request.url) if request.method == 'POST' else None)
        for width in [1440, 390]:
            self.page.set_viewport_size({'width': width, 'height': 900})
            self.page.goto('https://gallery.example.test/')
            form = self.page.locator('#client-access-settings')
            slider = form.get_by_label('Watermark density', exact=True)
            overlay = form.locator('[data-permission-watermark]')
            slider.focus(); slider.press('Home')
            expect(form.locator('[data-density-value]')).to_have_text('Light')
            expect(overlay).to_have_attribute('data-watermark-density', '1')
            expect(overlay).to_have_attribute('style', re.compile('background-size'))
            light = overlay.evaluate('el => el.style.backgroundSize')
            slider.press('End')
            expect(form.locator('[data-density-value]')).to_have_text('Dense')
            expect(overlay).not_to_have_attribute('style', re.compile(re.escape('background-size: ' + light)))
            none = form.get_by_role('radio', name='None', exact=True)
            none.check()
            expect(none).to_be_checked()
            expect(slider).to_be_disabled(); expect(overlay).to_be_hidden()
            reset = form.locator('[data-permissions-reset]')
            prompts = []
            def respond(dialog):
                prompts.append((dialog.type, dialog.message))
                if len(prompts) == 1:
                    dialog.dismiss()
                else:
                    dialog.accept()
            self.page.on('dialog', respond)
            try:
                reset.click()
                expect(slider).to_be_disabled()
                expect(slider).to_have_value('5')
                expect(overlay).to_be_hidden()
                reset.click()
            finally:
                self.page.remove_listener('dialog', respond)
            self.assertEqual(len(prompts), 2)
            for kind, message in prompts:
                self.assertEqual(kind, 'confirm')
                self.assertIn('Save changes', message)
            expect(slider).to_have_value('3'); expect(slider).to_be_enabled()
            expect(form.locator('[name=view_gallery]')).to_have_count(0)
            expect(self.page.locator('[name=visibility][value=private]')).to_be_checked()
            expect(form.locator('[name=share_gallery]')).to_be_checked()
            expect(form.locator('[name=comment]')).not_to_be_checked()
            save_bar = self.page.locator('.ca-save')
            expect(save_bar.locator('[data-permissions-status]')).to_have_text('Unsaved changes')
            save = save_bar.get_by_role('button', name='Save changes', exact=True)
            expect(save).to_be_visible()
            expect(save).to_have_attribute('form', 'client-access-settings')
            expect(overlay).to_have_attribute('data-watermark-density', '3')
            self.page.evaluate("""() => {
                const link = document.createElement('a');
                link.href = '/workspace';
                link.textContent = 'Leave settings';
                document.body.append(link);
                link.click();
            }""")
            dialog = self.page.locator('dialog.lp-gallery-leave')
            dialog.get_by_text('Keep editing').click()
            expect(slider).to_have_value('3')
            self.assertTrue(self.page.evaluate("!dispatchEvent(new Event('beforeunload',{cancelable:true}))"))
            save_bar.get_by_role('button', name='Discard').click()
            dialog = self.page.locator('dialog.lp-gallery-leave')
            expect(dialog.get_by_text('Keep editing')).to_be_focused()
            self.page.keyboard.press('Escape')
            expect(save_bar).to_be_visible()
            expect(slider).to_have_value('3')
            save_bar.get_by_role('button', name='Discard').click()
            dialog.get_by_text('Discard changes').click()
            expect(slider).to_have_value('4')
            expect(overlay).to_have_attribute('data-watermark-density', '4')
            expect(save_bar).to_be_hidden()
        self.assertEqual(posts, [])

    def test_dynamic_search_watermarks_are_initialized_and_brand_is_svg_text(self):
        self.html = '<!doctype html><meta charset="utf-8"><body><script src="/static/js/client_gallery_watermark.js" defer></script></body>'
        self.page.goto('https://gallery.example.test/')
        self.page.evaluate('''() => {
            const overlay = document.createElement('span');
            overlay.dataset.galleryWatermark = '';
            overlay.dataset.watermarkLabel = '<script>alert(1)</script> & Studio';
            document.body.append(overlay);
        }''')
        overlay = self.page.locator('[data-gallery-watermark]')
        expect(overlay).to_have_attribute('style', re.compile('data:image/svg'))
        xml = overlay.evaluate('el => decodeURIComponent(el.style.backgroundImage)')
        self.assertIn('&lt;script&gt;', xml)
        self.assertNotIn('<script>', xml)

    def test_masonry_toolbar_actions_and_keyboard_slider_on_desktop_and_mobile(self):
        for width in [1440, 390]:
            with self.subTest(width=width):
                context = gallery_context()
                context.update(can_favorite=True, can_download_gallery=True,
                               can_share_gallery=True, access_token='toolbar-test-token',
                               stable_gallery_url='https://gallery.example.test/')
                context['photos'].append(SimpleNamespace(pk=2, delivery_url='/photo.svg',
                    is_client_favorite=True, client_filter_categories=''))
                self.html = render_to_string('galleries/designs/masonry.html', context)
                self.page.set_viewport_size({'width': width, 'height': 900})
                self.page.goto('https://gallery.example.test/')
                toolbar = self.page.locator('.ms-toolbar--refresh')
                grid = self.page.locator('[data-grid]')
                slider = self.page.get_by_role('slider', name='Grid columns')
                if width == 1440:
                    expect(slider).to_have_value('4')
                else:
                    expect(toolbar.get_by_role('button', name='Two columns')).to_have_attribute('aria-pressed', 'true')
                self.assertLessEqual(self.page.evaluate('document.documentElement.scrollWidth'), width)
                favorite = toolbar.get_by_role('button', name='Favorites', exact=True)
                self.assertGreaterEqual(favorite.bounding_box()['height'], 44)
                favorite.click()
                expect(favorite).to_have_attribute('aria-pressed', 'true')
                expect(self.page.locator('.ms-photo:visible')).to_have_count(1)
                favorite.click()
                expect(self.page.locator('.ms-photo:visible')).to_have_count(2)
                if width == 1440:
                    slider.focus()
                    self.page.keyboard.press('End')
                    expect(grid).to_have_css('column-count', '6')
                    expect(slider).to_have_attribute('aria-valuetext', '6 columns')
                    self.page.keyboard.press('Home')
                else:
                    toolbar.get_by_role('button', name='Three columns').click()
                    expect(grid).to_have_css('column-count', '3')
                    toolbar.get_by_role('button', name='Two columns').click()
                expect(grid).to_have_css('column-count', '2')
                expect(toolbar.get_by_role('link', name='Download', exact=False)).to_have_attribute(
                    'href', reverse('galleries:client_gallery_download_all', args=['toolbar-test-token']))
                expect(toolbar.get_by_role('button', name='Share', exact=True)).to_have_count(0)
                self.page.locator('[data-nav-share]').click()
                dialog = self.page.locator('[data-gallery-panel]')
                expect(dialog).to_be_visible()
                dialog.get_by_role('button', name='QR code', exact=True).click()
                expect(dialog.locator('#lp-share-qr img')).to_be_visible()
                expect(dialog.get_by_role('link', name='Download PNG')).to_have_attribute(
                    'href', re.compile('^data:image/png;base64,'))
                dialog.get_by_role('button', name='Close sharing', exact=True).click()
                expect(dialog).not_to_be_visible()
