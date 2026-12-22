"""
The reports of the nights the server serves
"""

import re
from pathlib import Path

from ztfalertvalidation.paths import REPORT_NAME

NIGHT_PATTERN = re.compile(r"\d{8}")
FAILURE_NAME = "failures_{night}.csv"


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
