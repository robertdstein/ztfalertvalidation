"""
Scripts for logging the quadrants only one pipeline processed
"""

import logging
from pathlib import Path

import pandas as pd

from ztfalertvalidation.checks import list_asymmetric_failures

logger = logging.getLogger(__name__)

COLUMNS = ["night", "jd", "rcid", "filter", "n_ipac", "n_dza", "missing_from"]


def build_failure_table(night: str, data_dir: Path | None = None) -> pd.DataFrame:
    """
    Tabulate every quadrant of a night that only one pipeline processed

    One row per quadrant, naming the exposure it belongs to, the filter it was
    taken in, the alerts each pipeline produced, and the pipeline that
    produced none.

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Table of one row per quadrant
    """
    failures = list_asymmetric_failures(night, data_dir).reset_index()

    failures["night"] = night
    failures["missing_from"] = failures["n_dza"].eq(0).map({True: "DZA", False: "IPAC"})

    return failures[COLUMNS].sort_values(["jd", "rcid"])


def write_failure_log(night: str, path: Path, data_dir: Path | None = None) -> None:
    """
    Write every quadrant of a night that only one pipeline processed, as csv

    :param night: Night, as a 'YYYYMMDD' string
    :param path: Path of the file to write
    :param data_dir: Path to data directory
    :return: None
    """
    table = build_failure_table(night, data_dir)
    table.to_csv(path, index=False)

    logger.info(f"Wrote {len(table)} failures to {path}")
