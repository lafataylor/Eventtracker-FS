"""Instagram media downloads on an IPv4-only host, and LastRun retry.

Production EC2 has no IPv6 outbound route. urllib3 still asks DNS for
AAAA records whenever Python reports IPv6 support, then
``requests`` fails with ``Network is unreachable`` on
``instagram.<pop>.fna.fbcdn.net``. ``process_post`` swallows that error
and ``clean_label_and_save`` still advances LastRun, so the post is
never fetched again.

These tests stay offline: a local HTTP server stands in for the CDN,
and DNS is patched so the hostname looks dual-stack with a dead IPv6
address. Apify and OpenAI are not called.
"""
import json
import os
import socket
import tempfile
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from unittest import mock

from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from PIL import Image

from c_admin.models import LastRun, Logs
from event.models import BlacklistedLink


HOST = 'instagram.ftest1-1.fna.fbcdn.net'
FALLBACK_HOST = 'scontent.cdninstagram.com'


def _recent_post_ts():
    # Relative to now so the fixture stays inside any recency window on
    # every calendar day. 2026-12-27: a hardcoded 2026-12-20 stamp aged out.
    return (timezone.now() - timedelta(hours=2)).strftime(
        '%Y-%m-%dT%H:%M:%S.000Z')


def _marker():
    return timezone.now() - timedelta(days=1)


def _jpeg_bytes():
    buf = BytesIO()
    Image.new('RGB', (32, 32), (20, 80, 160)).save(buf, format='JPEG')
    return buf.getvalue()


JPEG = _jpeg_bytes()


class _Handler(BaseHTTPRequestHandler):
    hits = []

    def do_GET(self):
        type(self).hits.append((self.headers.get('Host'), self.path))
        self.send_response(200)
        self.send_header('Content-Type', 'image/jpeg')
        self.send_header('Content-Length', str(len(JPEG)))
        self.end_headers()
        self.wfile.write(JPEG)

    def log_message(self, format, *args):
        return


def _serve():
    server = HTTPServer(('127.0.0.1', 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def _ipv6_only_unspec_getaddrinfo(orig, ipv4_hosts=None, ipv6_only_hosts=None):
    """AF_UNSPEC returns only an unroutable AAAA, matching the nightly error.

    Production logs show ``Network is unreachable`` on
    ``instagram.<pop>.fna.fbcdn.net``. Dual-stack answers that also include
    an A record succeed today because urllib3 tries the next address; the
    failing nights are the ones where the resolver handed back IPv6 only
    (or an IPv6-only edge). ``ipv4_hosts`` still have an A record when the
    client asks for AF_INET. ``ipv6_only_hosts`` have no A record at all.
    """
    ipv4_hosts = set(ipv4_hosts or [HOST])
    ipv6_only_hosts = set(ipv6_only_hosts or [])

    def fake(host, port, family=0, type=0, proto=0, flags=0):
        if host in ipv4_hosts or host in ipv6_only_hosts:
            ipv6 = (socket.AF_INET6, socket.SOCK_STREAM, 6, '',
                    ('2001:db8::1', port, 0, 0))
            ipv4 = (socket.AF_INET, socket.SOCK_STREAM, 6, '',
                    ('127.0.0.1', port))
            if host in ipv6_only_hosts:
                if family == socket.AF_INET:
                    return []
                return [ipv6]
            if family == socket.AF_INET:
                return [ipv4]
            if family == socket.AF_INET6:
                return [ipv6]
            # AF_UNSPEC: IPv6 only, which is the production failure mode.
            return [ipv6]
        return orig(host, port, family, type, proto, flags)

    return fake


def _image_item(short='FAIL1'):
    return {
        'type': 'Image',
        'shortCode': short,
        'timestamp': _recent_post_ts(),
        'displayUrl': 'https://cdn.example/%s.jpg' % short,
        'caption': 'tonight',
        'ownerUsername': 'venue',
    }


class Ipv4MediaDownloadTests(SimpleTestCase):
    def setUp(self):
        _Handler.hits = []
        self.server = _serve()
        self.port = self.server.server_address[1]
        self.url = 'http://%s:%s/flyer.jpg' % (HOST, self.port)
        self._orig_gai = socket.getaddrinfo
        self.gai = mock.patch(
            'socket.getaddrinfo',
            side_effect=_ipv6_only_unspec_getaddrinfo(self._orig_gai),
        )
        self.gai.start()
        self.addCleanup(self.gai.stop)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)

    def test_default_requests_hits_unroutable_ipv6_first(self):
        # Documents the production failure: AF_UNSPEC returns only AAAA,
        # and this host cannot open that IPv6 socket.
        import requests
        with self.assertRaises(requests.exceptions.ConnectionError) as caught:
            requests.get(self.url, timeout=2)
        self.assertIn('Network is unreachable', str(caught.exception))

    def test_image_download_uses_ipv4_when_ipv6_is_unroutable(self):
        from c_admin.scraper import download_and_save_image

        fd, save_path = tempfile.mkstemp(suffix='.jpeg')
        os.close(fd)
        os.remove(save_path)
        try:
            with mock.patch('c_admin.scraper.log_step_completed'), \
                    mock.patch('c_admin.scraper.log_step_failed'), \
                    mock.patch.dict(os.environ, {'MEDIA_RETRY_ATTEMPTS': '1'}, clear=False):
                download_and_save_image(self.url, save_path)
            self.assertTrue(os.path.exists(save_path))
            saved = Image.open(save_path)
            self.assertEqual(saved.size, (32, 32))
            self.assertTrue(_Handler.hits)
        finally:
            if os.path.exists(save_path):
                os.remove(save_path)

    def test_first_frame_download_uses_ipv4_when_ipv6_is_unroutable(self):
        from c_admin.scraper import download_and_save_first_frame

        class FakeReader:
            def get_data(self, idx):
                import numpy as np
                img = Image.new('RGB', (64, 96), (40, 120, 200))
                for x in range(64):
                    img.putpixel((x, 0), (min(255, 40 + x), 120, 200))
                return np.asarray(img)

            def get_meta_data(self):
                return {'fps': 30, 'duration': 1.0}

            def count_frames(self):
                return 30

            def close(self):
                pass

        fd, save_path = tempfile.mkstemp(suffix='.jpeg')
        os.close(fd)
        os.remove(save_path)
        try:
            with mock.patch('c_admin.scraper.imageio.get_reader', return_value=FakeReader()), \
                    mock.patch('c_admin.scraper.log_step_completed'), \
                    mock.patch('c_admin.scraper.log_step_failed'), \
                    mock.patch.dict(os.environ, {'MEDIA_RETRY_ATTEMPTS': '1'}, clear=False):
                download_and_save_first_frame(self.url, save_path)
            self.assertTrue(os.path.exists(save_path))
            self.assertTrue(_Handler.hits)
        finally:
            if os.path.exists(save_path):
                os.remove(save_path)

    def test_manual_slide_download_uses_ipv4_when_ipv6_is_unroutable(self):
        from c_admin.post_ingest import fast_download

        fd, save_path = tempfile.mkstemp(suffix='.jpeg')
        os.close(fd)
        try:
            fast_download(self.url, save_path, timeout=2)
            with open(save_path, 'rb') as handle:
                self.assertEqual(handle.read()[:2], b'\xff\xd8')
        finally:
            os.remove(save_path)

    def test_fbcdn_host_falls_back_to_scontent_when_name_is_ipv6_only(self):
        from c_admin.media_fetch import ipv4_fallback_url, media_get
        from c_admin.scraper import download_and_save_image

        fallback = ipv4_fallback_url(
            'https://instagram.ftest1-1.fna.fbcdn.net/v/t51/flyer.jpg?sig=1'
        )
        self.assertEqual(
            fallback,
            'https://scontent.cdninstagram.com/v/t51/flyer.jpg?sig=1',
        )

        self.gai.stop()
        self.gai = mock.patch(
            'socket.getaddrinfo',
            side_effect=_ipv6_only_unspec_getaddrinfo(
                self._orig_gai,
                ipv4_hosts=[FALLBACK_HOST],
                ipv6_only_hosts=[HOST],
            ),
        )
        self.gai.start()

        response = media_get(self.url, timeout=2)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content[:2], b'\xff\xd8')

        fd, save_path = tempfile.mkstemp(suffix='.jpeg')
        os.close(fd)
        os.remove(save_path)
        try:
            with mock.patch('c_admin.scraper.log_step_completed'), \
                    mock.patch('c_admin.scraper.log_step_failed'), \
                    mock.patch.dict(os.environ, {'MEDIA_RETRY_ATTEMPTS': '1'}, clear=False):
                download_and_save_image(self.url, save_path)
            self.assertTrue(os.path.exists(save_path))
        finally:
            if os.path.exists(save_path):
                os.remove(save_path)


def requests_connection_error():
    import requests
    return requests.exceptions.ConnectionError(
        "HTTPSConnectionPool(host='instagram.ftest1-1.fna.fbcdn.net', port=443): "
        "Max retries exceeded (Caused by NewConnectionError("
        "\"Failed to establish a new connection: [Errno 101] Network is unreachable\"))"
    )


class MediaFailureLastRunTests(TestCase):
    def setUp(self):
        from c_admin.media_failures import reset_account
        reset_account('venue')
        self.marker = _marker()
        LastRun.objects.create(account='venue', last_run=str(self.marker.timestamp()))
        self.output = tempfile.NamedTemporaryFile(
            mode='w', suffix='.json', delete=False,
        )
        self.output.write('[]')
        self.output.close()
        self.addCleanup(lambda: os.path.exists(self.output.name) and os.remove(self.output.name))

    def _last_run(self):
        return LastRun.objects.get(account='venue').last_run

    def _label(self):
        from c_admin.scraper import clean_label_and_save
        with mock.patch('c_admin.scraper.save_events', return_value=0), \
                mock.patch('c_admin.scraper.saveImage', return_value='https://cdn.example/hosted.jpg'):
            return clean_label_and_save(
                'venue', '1', self.output.name, {'users': {'venue': {}}}, {},
            )

    def test_process_post_download_failure_does_not_advance_last_run(self):
        from c_admin.scraper import process_post

        with mock.patch('c_admin.scraper.is_link_blacklisted', return_value=False), \
                mock.patch('c_admin.scraper.is_image_url_existing', return_value=False), \
                mock.patch(
                    'c_admin.scraper.download_and_save_image',
                    side_effect=requests_connection_error(),
                ), \
                mock.patch.dict(os.environ, {'MEDIA_RETRY_ATTEMPTS': '1'}, clear=False):
            objs = process_post(
                _image_item(), 'venue', 'bio', None, self.marker.timestamp(),
            )
        self.assertEqual(objs, [])
        self._label()
        self.assertEqual(self._last_run(), str(self.marker.timestamp()))
        self.assertTrue(
            Logs.objects.filter(
                status='Step Failed',
                message__contains='[MEDIA_FAIL] account=venue shortcode=FAIL1',
            ).exists()
        )

    def test_successful_download_still_advances_last_run(self):
        from c_admin.scraper import process_post

        fd, save_path = tempfile.mkstemp(suffix='.jpeg')
        os.close(fd)
        Image.new('RGB', (16, 16), (1, 2, 3)).save(save_path, format='JPEG')
        self.addCleanup(lambda: os.path.exists(save_path) and os.remove(save_path))

        def fake_download(url, path):
            # process_post writes posters/<account>/<shortcode>.jpeg. A git
            # archive (autodeploy) has no posters/ tree; the real downloader
            # creates the directory, so the mock must too. 2026-12-27.
            os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
            Image.open(save_path).save(path)

        with mock.patch('c_admin.scraper.is_link_blacklisted', return_value=False), \
                mock.patch('c_admin.scraper.is_image_url_existing', return_value=False), \
                mock.patch('c_admin.scraper.download_and_save_image', side_effect=fake_download):
            objs = process_post(
                _image_item('OK1'), 'venue', 'bio', None, self.marker.timestamp(),
            )
        self.assertEqual(len(objs), 1)
        with open(self.output.name, 'w') as handle:
            json.dump(objs, handle)
        before = timezone.now().timestamp()
        self._label()
        self.assertGreaterEqual(float(self._last_run()), before - 1)

    def test_dead_url_gives_up_after_three_nights_and_advances_last_run(self):
        from c_admin.scraper import process_post

        for days_ago in (2, 1):
            stamped = (timezone.now() - timedelta(days=days_ago)).strftime(
                '%Y-%m-%d %H:%M:%S'
            )
            Logs.objects.create(
                scraped_at=stamped,
                status='Step Failed',
                message='[MEDIA_FAIL] account=venue shortcode=FAIL1 '
                        'link=https://www.instagram.com/p/FAIL1/ url=https://cdn.example/FAIL1.jpg',
            )

        with mock.patch('c_admin.scraper.is_link_blacklisted', return_value=False), \
                mock.patch('c_admin.scraper.is_image_url_existing', return_value=False), \
                mock.patch(
                    'c_admin.scraper.download_and_save_image',
                    side_effect=requests_connection_error(),
                ), \
                mock.patch.dict(os.environ, {'MEDIA_RETRY_ATTEMPTS': '1'}, clear=False):
            process_post(
                _image_item(), 'venue', 'bio', None, self.marker.timestamp(),
            )
        before = timezone.now().timestamp()
        self._label()
        self.assertGreaterEqual(float(self._last_run()), before - 1)
        self.assertTrue(
            BlacklistedLink.objects.filter(
                url='https://www.instagram.com/p/FAIL1/',
            ).exists()
        )

    def test_partial_account_success_still_holds_last_run_for_failed_post(self):
        from c_admin.scraper import process_post

        fd, save_path = tempfile.mkstemp(suffix='.jpeg')
        os.close(fd)
        Image.new('RGB', (16, 16), (1, 2, 3)).save(save_path, format='JPEG')
        self.addCleanup(lambda: os.path.exists(save_path) and os.remove(save_path))

        def maybe_download(url, path):
            if 'FAIL1' in url:
                raise requests_connection_error()
            os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
            Image.open(save_path).save(path)

        with mock.patch('c_admin.scraper.is_link_blacklisted', return_value=False), \
                mock.patch('c_admin.scraper.is_image_url_existing', return_value=False), \
                mock.patch('c_admin.scraper.download_and_save_image', side_effect=maybe_download), \
                mock.patch.dict(os.environ, {'MEDIA_RETRY_ATTEMPTS': '1'}, clear=False):
            ok = process_post(
                _image_item('OK1'), 'venue', 'bio', None, self.marker.timestamp(),
            )
            bad = process_post(
                _image_item('FAIL1'), 'venue', 'bio', None, self.marker.timestamp(),
            )
        self.assertEqual(len(ok), 1)
        self.assertEqual(bad, [])
        with open(self.output.name, 'w') as handle:
            json.dump(ok, handle)
        self._label()
        self.assertEqual(self._last_run(), str(self.marker.timestamp()))
