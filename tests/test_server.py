"""
Tests for serving the report of each night
"""

import logging
import unittest
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import partial
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from helpers import NIGHT

from ztfalertvalidation.server import (
    PACKAGE,
    REPORT_NAME,
    REQUEST_FIELD,
    PageLog,
    ReportHandler,
    get_next_run,
    list_reports,
    read_run_time,
    watch_logs,
)

PAGE = "<html>the report of a night</html>"
MISSING_NIGHT = "20000101"
NEW_NIGHT = "20261231"


@contextmanager
def serving(
    data_dir: Path, requests: "Queue[str]", log: PageLog | None = None
) -> Iterator[str]:
    """
    Serve a directory of reports, for as long as the caller needs it

    :param data_dir: Path to data directory
    :param requests: Nights to validate
    :param log: Handler holding the log lines to show
    :return: Url the reports are served at
    """
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        partial(
            ReportHandler,
            data_dir=data_dir,
            requests=requests,
            log=log if log is not None else PageLog(),
        ),
    )
    Thread(target=server.serve_forever, daemon=True).start()

    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


def ask_for(url: str, night: str) -> int:
    """
    Ask the server to validate a night

    :param url: Url the reports are served at
    :param night: Night to ask for
    :return: Status code the server answered with
    """
    request = Request(
        url,
        data=urlencode({REQUEST_FIELD: night}).encode("utf-8"),
        method="POST",
    )

    try:
        with urlopen(request) as response:
            return int(response.status)
    except HTTPError as error:
        return int(error.code)


class TestServer(unittest.TestCase):
    """Tests for serving the report of each night"""

    def build_night(self, data_dir: Path) -> None:
        """
        Write the report of one night, as a validated night holds it

        :param data_dir: Path to data directory
        :return: None
        """
        night_dir = data_dir / NIGHT
        night_dir.mkdir()
        (night_dir / REPORT_NAME.format(night=NIGHT)).write_text(PAGE)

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
            self.build_night(data_dir)

            self.assertEqual(list_reports(data_dir), [NIGHT])

            with serving(data_dir, Queue()) as url:
                with urlopen(f"{url}/{NIGHT}") as response:
                    self.assertEqual(response.read().decode(), PAGE)

                with urlopen(url) as response:
                    page = response.read().decode()

                self.assertIn(NIGHT, page)
                self.assertIn("is due at", page)

                with self.assertRaises(HTTPError) as missing:
                    with urlopen(f"{url}/{MISSING_NIGHT}"):
                        pass

                self.assertEqual(missing.exception.code, HTTPStatus.NOT_FOUND)

    def test_a_night_is_asked_for_only_once_it_is_missing(self):
        """Test that a night already in the data directory is refused"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            self.build_night(data_dir)
            requests: Queue[str] = Queue()

            with serving(data_dir, requests) as url:
                self.assertEqual(ask_for(url, NIGHT), HTTPStatus.CONFLICT)
                self.assertEqual(ask_for(url, "tonight"), HTTPStatus.BAD_REQUEST)
                self.assertTrue(requests.empty())

                self.assertEqual(ask_for(url, NEW_NIGHT), HTTPStatus.OK)
                self.assertEqual(list(requests.queue), [NEW_NIGHT])

                with urlopen(url) as response:
                    page = response.read().decode()
                    self.assertEqual(response.headers["Cache-Control"], "no-store")

                self.assertIn(NEW_NIGHT, page)
                self.assertIn('http-equiv="refresh"', page)

    def test_the_log_is_shown_on_the_index(self):
        """Test that what the package logs reaches the bottom of the index"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            self.build_night(data_dir)
            page_log = watch_logs()

            try:
                with serving(data_dir, Queue(), page_log) as url:
                    self.assertEqual(ask_for(url, NEW_NIGHT), HTTPStatus.OK)

                    with urlopen(url) as response:
                        page = response.read().decode()
            finally:
                logging.getLogger(PACKAGE).removeHandler(page_log)

            self.assertIn(f"Taking a request for {NEW_NIGHT}", page)
