"""
Serving the report of each night, and validating one each day
"""

import logging
import threading
from datetime import time as clock
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from queue import Queue

from ztfalertvalidation.paths import get_data_dir
from ztfalertvalidation.server.handler import ReportHandler
from ztfalertvalidation.server.log import watch_logs
from ztfalertvalidation.server.schedule import (
    DEFAULT_RUN_TIME,
    run_daily,
    run_requests,
)

logger = logging.getLogger(__name__)

DEFAULT_PORT = 8000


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
