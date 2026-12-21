"""
Validating the nights asked for, and the night of each day
"""

import logging
import time
from datetime import UTC, datetime
from datetime import time as clock
from datetime import timedelta
from pathlib import Path
from queue import Queue

from ztfalertvalidation.cleanup import remove_failed_night
from ztfalertvalidation.server.validate import validate_night

logger = logging.getLogger(__name__)

DEFAULT_RUN_TIME = clock(18, 0)


def read_run_time(value: str) -> clock:
    """
    Read a time of day, as 'HH:MM' in UTC

    :param value: Time of day
    :return: Time of day
    """
    return datetime.strptime(value, "%H:%M").time()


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
            remove_failed_night(night, data_dir)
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
