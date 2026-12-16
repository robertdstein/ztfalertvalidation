"""
Scripts for removing the alerts of a night once it has been validated
"""

import logging
import shutil
from pathlib import Path

from ztfalertvalidation.paths import (
    DZA_DIR_NAME,
    IPAC_DIR_PATTERN,
    get_night_dir,
)

logger = logging.getLogger(__name__)


def remove_alerts(night: str, data_dir: Path | None = None) -> None:
    """
    Remove the avro alerts of a night, keeping everything built from them

    The report, the failure log and the cached parquet tables are left where
    they are, and the alerts of a night taken again are downloaded anew.

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: None
    """
    night_dir = get_night_dir(night, data_dir)
    alert_dirs = [night_dir / DZA_DIR_NAME, *night_dir.glob(IPAC_DIR_PATTERN)]

    for alert_dir in alert_dirs:
        if not alert_dir.is_dir():
            continue

        shutil.rmtree(alert_dir)
        logger.info(f"Removed {alert_dir}")
