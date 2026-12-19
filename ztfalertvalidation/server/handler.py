"""
Answering a request for the index, for a report, or for a night to validate
"""

import logging
from datetime import UTC, datetime
from datetime import time as clock
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from queue import Queue
from typing import Any
from urllib.parse import parse_qs

from ztfalertvalidation.server.log import PageLog
from ztfalertvalidation.server.page import INDEX
from ztfalertvalidation.server.reports import (
    NIGHT_PATTERN,
    REPORT_NAME,
    list_reports,
)
from ztfalertvalidation.server.schedule import DEFAULT_RUN_TIME, get_next_run

logger = logging.getLogger(__name__)

REQUEST_FIELD = "night"


class ReportHandler(BaseHTTPRequestHandler):
    """Handler giving the report of a night, and the index of the nights"""

    def __init__(
        self,
        *args: Any,
        data_dir: Path,
        requests: "Queue[str]",
        log: PageLog,
        run_time: clock = DEFAULT_RUN_TIME,
        **kwargs: Any,
    ) -> None:
        self.data_dir = data_dir
        self.requests = requests
        self.log = log
        self.run_time = run_time
        super().__init__(*args, **kwargs)

    def send_page(self, page: str) -> None:
        """
        Send one html page

        :param page: Page to send
        :return: None
        """
        body = page.encode("utf-8")

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        """
        Answer a request for the index, or for the report of one night

        The index refreshes itself while a night is waiting or being
        validated, so its log is followed as the run goes.

        :return: None
        """
        night = self.path.strip("/")

        if night == "":
            due = get_next_run(datetime.now(UTC), self.run_time)
            self.send_page(
                INDEX.render(
                    nights=list_reports(self.data_dir),
                    requested=list(self.requests.queue),
                    running=self.requests.unfinished_tasks > 0,
                    due_night=f"{due:%Y%m%d}",
                    due=f"{due:%Y-%m-%d %H:%M} UTC",
                    log="\n".join(self.log.lines),
                )
            )
            return

        report = self.data_dir / night / REPORT_NAME.format(night=night)

        if NIGHT_PATTERN.fullmatch(night) and report.is_file():
            self.send_page(report.read_text(encoding="utf-8"))
            return

        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        """
        Take a request for a night, unless its directory is already there

        :return: None
        """
        length = int(self.headers.get("Content-Length", 0))
        fields = parse_qs(self.rfile.read(length).decode("utf-8"))
        night = fields.get(REQUEST_FIELD, [""])[0].strip()

        if NIGHT_PATTERN.fullmatch(night) is None:
            self.send_error(
                HTTPStatus.BAD_REQUEST, f"'{night}' is not a night of the form YYYYMMDD"
            )
            return

        if (self.data_dir / night).exists():
            self.send_error(
                HTTPStatus.CONFLICT,
                f"The night {night} is in the data directory already",
            )
            return

        self.requests.put(night)
        logger.info(f"Taking a request for {night}")

        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", "/")
        self.end_headers()
