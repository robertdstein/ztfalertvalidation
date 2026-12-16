"""
Tests for serving the report of each night
"""

import unittest
from datetime import UTC, datetime
from functools import partial
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import urlopen

from helpers import NIGHT

from ztfalertvalidation.server import (
    REPORT_NAME,
    ReportHandler,
    get_next_run,
    list_reports,
    read_run_time,
)

PAGE = "<html>the report of a night</html>"
MISSING_NIGHT = "20000101"


class TestServer(unittest.TestCase):
    """Tests for serving the report of each night"""

    def test_a_run_falls_due_once_a_day(self):
        """Test that a run due today is pushed to tomorrow once it has passed"""
        run_time = read_run_time("18:00")

        self.assertEqual(
            get_next_run(datetime(2026, 12, 4, 9, 0, tzinfo=UTC), run_time),
            datetime(2026, 12, 4, 18, 0, tzinfo=UTC),
        )
        self.assertEqual(
            get_next_run(datetime(2026, 12, 4, 19, 0, tzinfo=UTC), run_time),
            datetime(2026, 12, 5, 18, 0, tzinfo=UTC),
        )

    def test_a_report_is_served_by_night(self):
        """Test that each report is served, and listed on the index page"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            night_dir = data_dir / NIGHT
            night_dir.mkdir()
            (night_dir / REPORT_NAME.format(night=NIGHT)).write_text(PAGE)

            self.assertEqual(list_reports(data_dir), [NIGHT])

            server = ThreadingHTTPServer(
                ("127.0.0.1", 0), partial(ReportHandler, data_dir=data_dir)
            )
            Thread(target=server.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{server.server_port}"

            try:
                with urlopen(f"{url}/{NIGHT}") as response:
                    self.assertEqual(response.read().decode(), PAGE)

                with urlopen(url) as response:
                    self.assertIn(NIGHT, response.read().decode())

                with self.assertRaises(HTTPError) as missing:
                    with urlopen(f"{url}/{MISSING_NIGHT}"):
                        pass

                self.assertEqual(missing.exception.code, HTTPStatus.NOT_FOUND)
            finally:
                server.shutdown()
                server.server_close()
