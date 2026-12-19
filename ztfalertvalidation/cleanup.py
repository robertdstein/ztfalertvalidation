"""
Scripts for removing the alerts of a night once it has been validated
"""

import logging
from pathlib import Path

from ztfalertvalidation.avro import ALERT_PATTERN
from ztfalertvalidation.paths import (
    DZA_DIR_NAME,
    IPAC_DIR_PREFIX,
    get_data_dir,
    get_night_dir,
)

logger = logging.getLogger(__name__)


def remove_alerts(night: str, data_dir: Path | None = None) -> None:
    """
    Remove the avro alerts of a night, keeping everything built from them

    Each directory is named as the pipeline writing it names it, and only
    the avro files are removed, so a directory holding anything besides them
    is left where it is, with that content. The report, the failure log and
    the cached tables are untouched.

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: None
    """
    night_dir = get_night_dir(night, data_dir)
    alert_dirs = [
        night_dir / DZA_DIR_NAME,
        night_dir / f"{IPAC_DIR_PREFIX}{night}",
    ]

    for alert_dir in alert_dirs:
        if not alert_dir.is_dir():
            continue

        alerts = sorted(alert_dir.glob(ALERT_PATTERN))

        for path in alerts:
            path.unlink()

        logger.info(f"Removed {len(alerts)} alerts from {alert_dir}")

        kept = list(alert_dir.iterdir())

        if len(kept) > 0:
            logger.warning(
                f"Kept {len(kept)} files which are not alerts in {alert_dir}"
            )
            continue

        alert_dir.rmdir()
        logger.info(f"Removed {alert_dir}")


def remove_empty_night(night: str, data_dir: Path | None = None) -> None:
    """
    Remove the directory of a night where a run left nothing in it

    A run that fails early leaves the directory of its night behind holding
    nothing but the empty directories it had made, which would have the
    server refuse that night were it asked for again. A night holding any
    file at all is left where it is.

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: None
    """
    night_dir = get_data_dir(data_dir) / night

    if not night_dir.is_dir() or any(x.is_file() for x in night_dir.rglob("*")):
        return

    for path in sorted(night_dir.rglob("*"), reverse=True):
        path.rmdir()

    night_dir.rmdir()
    logger.info(f"Removed the empty {night_dir}")


def remove_failed_night(night: str, data_dir: Path | None = None) -> None:
    """
    Remove what a failed run of a night left behind

    The alerts it had downloaded go, and the directory of the night with
    them where nothing else was written, leaving the night to be asked for
    again. A report or a cached table of an earlier run stays.

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: None
    """
    if not (get_data_dir(data_dir) / night).is_dir():
        return

    remove_alerts(night, data_dir)
    remove_empty_night(night, data_dir)
