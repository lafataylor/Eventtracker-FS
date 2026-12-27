"""Reel / Video posters must prefer Apify displayUrl over first-frame grabs.

Instagram Reels often decode frame 0 as a vertical smear (one scanline
stretched across the whole image). The Apify post scraper already returns
displayUrl / thumbnailUrl as a proper JPEG poster — use that instead of
downloading the mp4 and decoding.
"""
import os
import tempfile
from unittest import mock

from django.test import SimpleTestCase
from PIL import Image

from c_admin.scraper import (
    _frame_indices_to_try,
    download_and_save_first_frame,
    looks_like_vertical_smear,
    normalize_apify_story_item_to_post_shape,
    process_post,
)
from c_admin.post_ingest import slide_image_urls


def _solid_image(size=(64, 96), color=(40, 120, 200)):
    img = Image.new('RGB', size, color)
    # Add horizontal variation so it is not mistaken for a blank smear.
    for x in range(size[0]):
        for y in range(0, size[1], 8):
            img.putpixel((x, y), (min(255, color[0] + x), color[1], color[2]))
    return img


def _vertical_smear_image(size=(64, 96)):
    """One scanline of horizontal content, copied onto every row."""
    img = Image.new('RGB', size)
    scanline = [(min(255, x * 4), 80, 160) for x in range(size[0])]
    for y in range(size[1]):
        for x, rgb in enumerate(scanline):
            img.putpixel((x, y), rgb)
    return img


class VerticalSmearDetectionTests(SimpleTestCase):
    def test_normal_image_is_not_smear(self):
        self.assertFalse(looks_like_vertical_smear(_solid_image()))

    def test_stretched_scanline_is_smear(self):
        self.assertTrue(looks_like_vertical_smear(_vertical_smear_image()))

    def test_blank_image_is_not_smear(self):
        # Near-blank frames are a different failure mode; do not treat as smear.
        self.assertFalse(looks_like_vertical_smear(Image.new('RGB', (64, 96), (0, 0, 0))))


class SlideImageUrlsVideoTests(SimpleTestCase):
    def test_video_prefers_display_url_over_video_url(self):
        post = {
            'type': 'Video',
            'displayUrl': 'https://cdn.example/poster.jpg',
            'videoUrl': 'https://cdn.example/clip.mp4',
        }
        self.assertEqual(slide_image_urls(post), ['https://cdn.example/poster.jpg'])


def _silence_scraper_logs():
    """process_post / first-frame helpers write Logs rows; keep unit tests DB-free."""
    return mock.patch.multiple(
        'c_admin.scraper',
        log_step_progressed=mock.DEFAULT,
        log_step_completed=mock.DEFAULT,
        log_step_failed=mock.DEFAULT,
    )


class ProcessPostVideoPosterTests(SimpleTestCase):
    def _video_item(self, **extra):
        item = {
            'type': 'Video',
            'shortCode': 'AbC123reel',
            'timestamp': '2099-01-01T00:00:00.000Z',
            'caption': 'tonight',
            'videoUrl': 'https://cdn.example/clip.mp4',
        }
        item.update(extra)
        return item

    def test_video_with_display_url_downloads_poster_not_first_frame(self):
        item = self._video_item(displayUrl='https://cdn.example/poster.jpg')
        with mock.patch('c_admin.scraper.is_link_blacklisted', return_value=False), \
                mock.patch('c_admin.scraper.is_image_url_existing', return_value=False), \
                mock.patch('c_admin.scraper.download_and_save_image') as dl_img, \
                mock.patch('c_admin.scraper.download_and_save_first_frame') as dl_frame, \
                _silence_scraper_logs():
            objs = process_post(item, 'venue.ig', 'bio', None, last_fetched=0)

        self.assertEqual(len(objs), 1)
        self.assertEqual(objs[0]['display_url'], 'https://cdn.example/poster.jpg')
        self.assertEqual(objs[0]['baseImageUrl'], 'https://cdn.example/poster.jpg')
        dl_img.assert_called_once()
        self.assertEqual(dl_img.call_args.args[0], 'https://cdn.example/poster.jpg')
        dl_frame.assert_not_called()

    def test_video_without_display_url_falls_back_to_first_frame(self):
        item = self._video_item()
        with mock.patch('c_admin.scraper.is_link_blacklisted', return_value=False), \
                mock.patch('c_admin.scraper.is_image_url_existing', return_value=False), \
                mock.patch('c_admin.scraper.download_and_save_image') as dl_img, \
                mock.patch('c_admin.scraper.download_and_save_first_frame') as dl_frame, \
                _silence_scraper_logs():
            objs = process_post(item, 'venue.ig', 'bio', None, last_fetched=0)

        self.assertEqual(len(objs), 1)
        self.assertEqual(objs[0]['display_url'], 'https://cdn.example/clip.mp4')
        dl_frame.assert_called_once()
        self.assertEqual(dl_frame.call_args.args[0], 'https://cdn.example/clip.mp4')
        dl_img.assert_not_called()

    def test_video_poster_download_failure_retries_first_frame_with_fallback(self):
        item = self._video_item(displayUrl='https://cdn.example/poster.jpg')
        with mock.patch('c_admin.scraper.is_link_blacklisted', return_value=False), \
                mock.patch('c_admin.scraper.is_image_url_existing', return_value=False), \
                mock.patch('c_admin.scraper.download_and_save_image',
                           side_effect=RuntimeError('cdn down')), \
                mock.patch('c_admin.scraper.download_and_save_first_frame') as dl_frame, \
                _silence_scraper_logs():
            objs = process_post(item, 'venue.ig', 'bio', None, last_fetched=0)

        self.assertEqual(len(objs), 1)
        dl_frame.assert_called_once()
        self.assertEqual(dl_frame.call_args.args[0], 'https://cdn.example/clip.mp4')
        self.assertEqual(
            dl_frame.call_args.kwargs.get('display_url'),
            'https://cdn.example/poster.jpg',
        )


class StoryNormalizePreservesDisplayUrlTests(SimpleTestCase):
    def test_video_story_keeps_display_url_for_poster(self):
        shaped = normalize_apify_story_item_to_post_shape({
            'type': 'Video',
            'pk': '999001',
            'timestamp': '2099-01-01T00:00:00.000Z',
            'videoUrl': 'https://cdn.example/story.mp4',
            'displayUrl': 'https://cdn.example/story-poster.jpg',
        }, 'venue.ig')
        self.assertIsNotNone(shaped)
        self.assertEqual(shaped['type'], 'Video')
        self.assertEqual(shaped['videoUrl'], 'https://cdn.example/story.mp4')
        self.assertEqual(shaped['displayUrl'], 'https://cdn.example/story-poster.jpg')


class FrameIndicesToTryTests(SimpleTestCase):
    """After rejecting frame 0, retry a few frames in (~0.1–0.3s), not mid-clip."""

    def test_early_offsets_not_mid_clip(self):
        class FakeReader:
            def get_meta_data(self):
                return {'fps': 30, 'duration': 4.0}

            def count_frames(self):
                return 120  # 4s @ 30fps — mid would be 60

        indices = _frame_indices_to_try(FakeReader())
        self.assertEqual(indices[0], 0)
        # ~0.1s / ~0.2s / ~0.3s at 30fps → frames 3, 6, 9
        self.assertEqual(indices[1:], [3, 6, 9])
        self.assertNotIn(60, indices)
        self.assertLess(max(indices), 30)  # stay in the first second

    def test_short_clip_clamps_without_inventing_mid(self):
        class FakeReader:
            def get_meta_data(self):
                return {'fps': 30, 'duration': 0.15}

            def count_frames(self):
                return 5  # last usable index is 4

        indices = _frame_indices_to_try(FakeReader())
        self.assertEqual(indices[0], 0)
        # 0.1s→3, 0.2s/0.3s clamp to last frame 4. Mid of 5 would be 2 — not added.
        self.assertEqual(indices, [0, 3, 4])
        self.assertNotIn(2, indices)


class FirstFrameSmearRetryTests(SimpleTestCase):
    def test_smear_frame0_retries_early_frame(self):
        smear = _vertical_smear_image()
        good = _solid_image()

        class FakeReader:
            def __init__(self):
                self.calls = []

            def get_data(self, idx):
                self.calls.append(idx)
                arr = smear if idx == 0 else good
                # imageio returns ndarray; PIL Image.fromarray accepts list-like
                import numpy as np
                return np.asarray(arr)

            def get_meta_data(self):
                return {'fps': 30, 'duration': 4.0}

            def count_frames(self):
                return 120

            def close(self):
                pass

        reader = FakeReader()
        response = mock.Mock()
        response.iter_content = mock.Mock(return_value=[b'fake-mp4-bytes'])
        response.raise_for_status = mock.Mock()

        fd, save_path = tempfile.mkstemp(suffix='.jpeg')
        os.close(fd)
        os.remove(save_path)

        try:
            with mock.patch('c_admin.media_fetch.media_get', return_value=response), \
                    mock.patch('c_admin.scraper.imageio.get_reader', return_value=reader), \
                    mock.patch('c_admin.scraper.os.remove'), \
                    _silence_scraper_logs():
                # Avoid tenacity sleeping on retries from outer decorator noise —
                # call the underlying function if wrapped.
                fn = download_and_save_first_frame
                while hasattr(fn, 'retry'):
                    fn = fn.__wrapped__
                fn('https://cdn.example/clip.mp4', save_path)

            self.assertTrue(os.path.exists(save_path))
            saved = Image.open(save_path)
            self.assertFalse(looks_like_vertical_smear(saved))
            self.assertEqual(reader.calls[0], 0)
            self.assertGreater(len(reader.calls), 1)
            # First retry should be ~0.1s (frame 3 @ 30fps), never mid-clip (60).
            self.assertEqual(reader.calls[1], 3)
            self.assertNotIn(60, reader.calls)
        finally:
            if os.path.exists(save_path):
                os.remove(save_path)

    def test_all_smear_falls_back_to_display_url(self):
        smear = _vertical_smear_image()

        class FakeReader:
            def get_data(self, idx):
                import numpy as np
                return np.asarray(smear)

            def get_meta_data(self):
                return {'fps': 30, 'duration': 1.0}

            def count_frames(self):
                return 30

            def close(self):
                pass

        response = mock.Mock()
        response.iter_content = mock.Mock(return_value=[b'fake-mp4-bytes'])
        response.raise_for_status = mock.Mock()

        fd, save_path = tempfile.mkstemp(suffix='.jpeg')
        os.close(fd)
        os.remove(save_path)

        try:
            with mock.patch('c_admin.media_fetch.media_get', return_value=response), \
                    mock.patch('c_admin.scraper.imageio.get_reader', return_value=FakeReader()), \
                    mock.patch('c_admin.scraper.os.remove'), \
                    mock.patch('c_admin.scraper.download_and_save_image') as dl_img, \
                    _silence_scraper_logs():
                fn = download_and_save_first_frame
                while hasattr(fn, 'retry'):
                    fn = fn.__wrapped__
                fn(
                    'https://cdn.example/clip.mp4',
                    save_path,
                    display_url='https://cdn.example/poster.jpg',
                )
            dl_img.assert_called_once_with('https://cdn.example/poster.jpg', save_path)
        finally:
            if os.path.exists(save_path):
                os.remove(save_path)
