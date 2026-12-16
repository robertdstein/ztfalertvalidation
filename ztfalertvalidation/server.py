"""
Scripts for serving the report of each night, and validating one each day
"""

import logging
import re
import threading
import time
from datetime import UTC, datetime
from datetime import time as clock
from datetime import timedelta
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from jinja2 import Template

from ztfalertvalidation.cleanup import remove_alerts
from ztfalertvalidation.download import download_ipac_alerts
from ztfalertvalidation.kafka import consume_dza_alerts
from ztfalertvalidation.logs import write_failure_log
from ztfalertvalidation.paths import get_data_dir, get_night_dir
from ztfalertvalidation.report import write_html_report

logger = logging.getLogger(__name__)

NIGHT_PATTERN = re.compile(r"\d{8}")
REPORT_NAME = "report_{night}.html"
FAILURE_NAME = "failures_{night}.csv"
DEFAULT_PORT = 8000
DEFAULT_RUN_TIME = clock(18, 0)

INDEX = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>ZTF alert validation</title>
<style>
body {
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif;
  color: #16181d;
  margin: 4rem auto;
  max-width: 30rem;
  padding: 0 1.5rem;
}
h1 { font-size: 1.3rem; margin-bottom: 1.5rem; }
ul { list-style: none; padding: 0; }
li { border-top: 1px solid #e2e5ea; padding: 0.6rem 0; }
a { color: #2f6f9f; text-decoration: none; }
a:hover { text-decoration: underline; }
p { color: #6b7280; }
</style>
</head>
<body>
<h1>ZTF alert validation</h1>
{% if nights %}
<ul>
{% for night in nights %}
<li><a href="/{{ night }}">{{ night }}</a></li>
{% endfor %}
</ul>
{% else %}
<p>No night has been validated yet.</p>
{% endif %}
</body>
</html>
""")


def read_run_time(value: str) -> clock:
    """
    Read a time of day, as 'HH:MM' in UTC

    :param value: Time of day
    :return: Time of day
    """
    return datetime.strptime(value, "%H:%M").time()


def list_reports(data_dir: Path) -> list[str]:
    """
    List the nights whose report has been written, most recent first

    :param data_dir: Path to data directory
    :return: Nights, as 'YYYYMMDD' strings
    """
    nights = [
        x.name
        for x in data_dir.iterdir()
        if NIGHT_PATTERN.fullmatch(x.name)
        and (x / REPORT_NAME.format(night=x.name)).is_file()
    ]

    return sorted(nights, reverse=True)


class ReportHandler(BaseHTTPRequestHandler):
    """Handler giving the report of a night, and the index of the nights"""

    def __init__(self, *args: Any, data_dir: Path, **kwargs: Any) -> None:
        self.data_dir = data_dir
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
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        """
        Answer a request for the index, or for the report of one night

        :return: None
        """
        night = self.path.strip("/")

        if night == "":
            self.send_page(INDEX.render(nights=list_reports(self.data_dir)))
            return

        report = self.data_dir / night / REPORT_NAME.format(night=night)

        if NIGHT_PATTERN.fullmatch(night) and report.is_file():
            self.send_page(report.read_text(encoding="utf-8"))
            return

        self.send_error(HTTPStatus.NOT_FOUND)


def validate_night(
    night: str, data_dir: Path | None = None, cleanup: bool = False
) -> None:
    """
    Download a night from both pipelines, and write its report and failures

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :param cleanup: Remove the alerts once the report is written
    :return: None
    """
    consume_dza_alerts(night, data_dir)
    download_ipac_alerts(night, data_dir)

    night_dir = get_night_dir(night, data_dir)

    write_html_report(night, night_dir / REPORT_NAME.format(night=night), data_dir)
    write_failure_log(night, night_dir / FAILURE_NAME.format(night=night), data_dir)

    if cleanup:
        remove_alerts(night, data_dir)


def get_next_run(now: datetime, run_time: clock) -> datetime:
    """
    Get the next time a run falls due

    :param now: Time now
    :param run_time: Time of day to run at, in UTC
    :return: Time of the next run
    """
    due = datetime.combine(now.date(), run_time, tzinfo=UTC)

    return due if due > now else due + timedelta(days=1)


def run_daily(
    run_time: clock, data_dir: Path | None = None, cleanup: bool = False
) -> None:
    """
    Validate the night of each day, at the time of day asked for

    A night is named by the UTC date it ends, which is the date of the run
    itself. A night that fails to validate is logged and left behind.

    :param run_time: Time of day to run at, in UTC
    :param data_dir: Path to data directory
    :param cleanup: Remove the alerts of a night once its report is written
    :return: None
    """
    while True:
        now = datetime.now(UTC)
        due = get_next_run(now, run_time)

        logger.info(f"Validating the night of {due:%Y-%m-%d} at {due:%H:%M} UTC")
        time.sleep((due - now).total_seconds())

        night = datetime.now(UTC).strftime("%Y%m%d")

        try:
            validate_night(night, data_dir, cleanup)
        except Exception:  # pylint: disable=broad-exception-caught
            logger.exception(f"Validating {night} failed")


def serve_reports(
    port: int = DEFAULT_PORT,
    run_time: clock = DEFAULT_RUN_TIME,
    data_dir: Path | None = None,
    cleanup: bool = False,
) -> None:
    """
    Serve the report of each night, validating the night of each day

    :param port: Port to serve on
    :param run_time: Time of day to validate a night at, in UTC
    :param data_dir: Path to data directory
    :param cleanup: Remove the alerts of a night once its report is written
    :return: None
    """
    directory = get_data_dir(data_dir)

    threading.Thread(
        target=run_daily, args=(run_time, data_dir, cleanup), daemon=True
    ).start()

    with ThreadingHTTPServer(
        ("", port), partial(ReportHandler, data_dir=directory)
    ) as server:
        logger.info(f"Serving the reports of {directory} on port {port}")
        server.serve_forever()
