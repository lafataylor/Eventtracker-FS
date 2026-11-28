"""saveImage must upload the flyer and must not write it into the log.

A nightly scrape on 2026-11-28 wrote 3.06 GiB into run_scrape.log. 99.9% of
that file was print() and logger.debug of the base64 for 5,134 images:
leftover debug from 2025-01-30, imported unchanged in PR #50.
"""
import base64
import io
import os
import tempfile
from unittest import mock

from django.test import SimpleTestCase

from c_admin.constants import IMAGE_UPLOAD_CLOUD_FUNCTION_URL
from c_admin.scraper import saveImage


class SaveImageLogTests(SimpleTestCase):
    def test_save_image_does_not_log_base64(self):
        raw = b"\x89PNG flyer-bytes-not-for-the-log\n" * 40
        payload = base64.b64encode(raw)
        needle = payload.decode("ascii")
        self.assertGreater(len(needle), 200)

        fd, path = tempfile.mkstemp(prefix="flyer-", suffix=".jpg")
        os.write(fd, raw)
        os.close(fd)

        response = mock.Mock()
        response.text = "https://hosted.example/flyer.jpg"
        try:
            with mock.patch("c_admin.scraper.requests.post", return_value=response) as post, \
                    mock.patch("c_admin.scraper.log_step_progressed") as progressed, \
                    mock.patch("sys.stdout", new_callable=io.StringIO) as stdout, \
                    self.assertLogs("django", level="DEBUG") as logs:
                result = saveImage(
                    exec_id="exec-99",
                    user="venue.name",
                    filename="flyer.jpg",
                    imagePath=path,
                    link="https://instagram.com/p/AbC123/",
                )
        finally:
            if os.path.exists(path):
                os.remove(path)

        self.assertEqual(result, "https://hosted.example/flyer.jpg")
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.kwargs["url"], IMAGE_UPLOAD_CLOUD_FUNCTION_URL)
        posted = post.call_args.kwargs["data"]
        # The cloud function still receives the payload. Only the log changes.
        self.assertEqual(posted["image"], payload)
        self.assertEqual(posted["exec_id"], "exec-99")
        self.assertEqual(posted["user"], "venue-name")
        self.assertEqual(posted["filename"], "flyer.jpg")
        self.assertEqual(posted["link"], "https://instagram.com/p/AbC123/")
        self.assertFalse(os.path.exists(path))

        progressed.assert_called_once()
        self.assertNotIn(needle, progressed.call_args.args[0])

        combined = stdout.getvalue() + "\n" + "\n".join(logs.output)
        self.assertNotIn(needle, combined)
        self.assertNotIn("CHECK:", combined)
        self.assertNotIn("Image details", combined)

        image_lines = [line for line in logs.output if line.startswith("INFO:django:saveImage ")]
        self.assertEqual(image_lines, [
            "INFO:django:saveImage filename=flyer.jpg "
            "link=https://instagram.com/p/AbC123/ user=venue.name "
            "bytes=%s exec_id=exec-99" % len(raw)
        ])
