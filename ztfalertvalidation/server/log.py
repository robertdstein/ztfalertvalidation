"""
The log of the server, as the index page carries it
"""

import logging
from collections import deque

PACKAGE = __name__.split(".", maxsplit=1)[0]
LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"
LOG_LINES = 400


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
