"""
Scripts for serving the report of each night, and validating one each day
"""

import logging
import re
import threading
import time
from collections import deque
from datetime import UTC, datetime
from datetime import time as clock
from datetime import timedelta
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Queue
from typing import Any
from urllib.parse import parse_qs

from jinja2 import Template

from ztfalertvalidation.cleanup import remove_alerts, remove_empty_night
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
REQUEST_FIELD = "night"
PACKAGE = __name__.split(".", maxsplit=1)[0]
LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"
LOG_LINES = 400

INDEX = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>ZTF alert validation</title>
{% if running %}<meta http-equiv="refresh" content="15">{% endif %}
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
form { border-top: 1px solid #e2e5ea; padding-top: 1rem; }
label { display: block; margin-bottom: 0.4rem; }
input, button { font: inherit; padding: 0.3rem 0.5rem; }
h2 { font-size: 1rem; margin-top: 2.5rem; }
pre {
  background: #f6f7f9;
  font-size: 0.75rem;
  line-height: 1.4;
  max-height: 25rem;
  overflow: auto;
  padding: 0.8rem;
  white-space: pre-wrap;
}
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
<p class="due">The night of {{ due_night }} is due at {{ due }}.</p>
<form method="post">
<label for="night">Validate another night</label>
<input id="night" name="night" placeholder="YYYYMMDD" pattern="[0-9]{8}" required>
<button type="submit">Request</button>
</form>
{% if requested %}
<p class="due">Waiting to be validated: {{ requested|join(", ") }}.</p>
{% endif %}
{% if log %}
<h2>Log</h2>
<pre>{{ log|e }}</pre>
{% endif %}
</body>
</html>
""")


class PageLog(logging.Handler):
    """Handler keeping the most recent log lines, to show on the index page"""

    def __init__(self, lines: int = LOG_LINES) -> None:
        super().__init__()
        self.lines: deque[str] = deque(maxlen=lines)
        self.setFormatter(logging.Formatter(LOG_FORMAT))

    def emit(self, record: logging.LogRecord) -> None:
        """
        Keep one log line

        :param record: Record to keep
        :return: None
        """
        self.lines.append(self.format(record))


def watch_logs() -> PageLog:
    """
    Keep what the package logs, so a validation can be followed on the page

    :return: Handler holding the most recent log lines
    """
    page_log = PageLog()
    package = logging.getLogger(PACKAGE)

    package.addHandler(page_log)
    package.setLevel(logging.INFO)

    return page_log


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


def run_requests(
    requests: "Queue[str]",
    data_dir: Path | None = None,
    cleanup: bool = False,
) -> None:
    """
    Validate each night asked for, one night at a time

    A night that fails to validate is logged, and the next one is taken up.

    :param requests: Nights to validate
    :param data_dir: Path to data directory
    :param cleanup: Remove the alerts of a night once its report is written
    :return: None
    """
    while True:
        night = requests.get()

        try:
            validate_night(night, data_dir, cleanup)
        except Exception:  # pylint: disable=broad-exception-caught
            logger.exception(f"Validating {night} failed")
            remove_empty_night(night, data_dir)
        finally:
            requests.task_done()


def run_daily(requests: "Queue[str]", run_time: clock) -> None:
    """
    Ask for the night of each day, at the time of day given

    A night is named by the UTC date it ends, which is the date of the run
    itself.

    :param requests: Nights to validate
    :param run_time: Time of day to run at, in UTC
    :return: None
    """
    while True:
        now = datetime.now(UTC)
        due = get_next_run(now, run_time)

        logger.info(f"Validating the night of {due:%Y-%m-%d} at {due:%H:%M} UTC")
        time.sleep((due - now).total_seconds())

        requests.put(datetime.now(UTC).strftime("%Y%m%d"))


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
    page_log = watch_logs()
    directory = get_data_dir(data_dir)
    requests: "Queue[str]" = Queue()

    threading.Thread(
        target=run_requests, args=(requests, data_dir, cleanup), daemon=True
    ).start()
    threading.Thread(target=run_daily, args=(requests, run_time), daemon=True).start()

    handler = partial(
        ReportHandler,
        data_dir=directory,
        requests=requests,
        log=page_log,
        run_time=run_time,
    )

    with ThreadingHTTPServer(("", port), handler) as server:
        logger.info(f"Serving the reports of {directory} on port {port}")
        server.serve_forever()
