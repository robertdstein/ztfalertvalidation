"""
Check comparing the number of alerts of each quadrant
"""

import logging
from pathlib import Path

import pandas as pd

from ztfalertvalidation.tables import FILTER_NAMES, get_dza_table, get_ipac_table

logger = logging.getLogger(__name__)

GROUP_COLUMNS = ["jd", "rcid"]
N_QUADRANTS = 64
PID_COLUMN = "pid"


def compare_quadrants(night: str, data_dir: Path | None = None) -> pd.DataFrame:
    """
    Compare the number of alerts of each quadrant

    All the alerts of one exposure share a jd, and each quadrant read out for
    that exposure has its own rcid. Every exposure gets a row per quadrant, so
    a quadrant with no alerts from either pipeline counts NA for both, while
    one that only a single pipeline produced alerts for counts zero for the
    other.

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Table with one row per quadrant of each exposure
    """
    counts = {
        "n_ipac": get_ipac_table(night, data_dir).value_counts(GROUP_COLUMNS),
        "n_dza": get_dza_table(night, data_dir).value_counts(GROUP_COLUMNS),
    }

    df = pd.DataFrame(counts)

    quadrants = pd.MultiIndex.from_product(
        [df.index.get_level_values("jd").unique().sort_values(), range(N_QUADRANTS)],
        names=GROUP_COLUMNS,
    )
    df = df.reindex(quadrants)

    seen = df.notna().any(axis="columns")
    df[seen] = df[seen].fillna(0)

    logger.info(f"Found {len(df)} quadrants over {count_exposures(df)} exposures")

    return df.astype("Int64")


def count_exposures(df: pd.DataFrame) -> int:
    """
    Count the exposures of a table indexed by exposure and quadrant

    :param df: Table of quadrants
    :return: Number of exposures
    """
    return int(df.index.get_level_values("jd").nunique())


def get_exposure_filters(night: str, data_dir: Path | None = None) -> pd.Series:
    """
    Get the filter each exposure of a night was taken in

    Every alert of an exposure carries the same filter, so one alert of it
    gives the exposure's.

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Filter of each exposure, by jd
    """
    alerts = pd.concat(
        [
            get_ipac_table(night, data_dir)[["jd", "fid"]],
            get_dza_table(night, data_dir)[["jd", "fid"]],
        ]
    )
    filters = alerts.drop_duplicates("jd").set_index("jd")["fid"]

    return filters.map(FILTER_NAMES)


def get_quadrant_pids(night: str, data_dir: Path | None = None) -> pd.DataFrame:
    """
    Get the science image each pipeline processed for each quadrant

    Every alert of a quadrant comes from the same science image, so one alert
    of it gives the image's processing id.

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Processing id of each pipeline, by jd and rcid
    """
    tables = {
        "pid_ipac": get_ipac_table(night, data_dir),
        "pid_dza": get_dza_table(night, data_dir),
    }

    return pd.DataFrame(
        {
            name: table.groupby(GROUP_COLUMNS)[PID_COLUMN].first()
            for name, table in tables.items()
        }
    ).astype("Int64")


def list_asymmetric_failures(night: str, data_dir: Path | None = None) -> pd.DataFrame:
    """
    List the quadrants that one pipeline processed and the other did not

    A quadrant that neither pipeline produced alerts for is left out, since
    nothing distinguishes a quadrant that went unread from one that yielded
    no alerts.

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Table with one row per asymmetric processing failure
    """
    df = compare_quadrants(night, data_dir)
    failures = df[(df == 0).any(axis="columns")]

    filters = get_exposure_filters(night, data_dir)
    failures = failures.assign(
        filter=filters.reindex(failures.index.get_level_values("jd")).to_numpy()
    )

    logger.info(f"Found {len(failures)} asymmetric processing failures")

    return failures
