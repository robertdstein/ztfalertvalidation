"""
Command line entry point for validating a night
"""

import argparse
import logging
from pathlib import Path

from ztfalertvalidation.checks.values import CHECK_HISTORY
from ztfalertvalidation.cleanup import remove_alerts
from ztfalertvalidation.download import download_ipac_alerts
from ztfalertvalidation.kafka import consume_dza_alerts
from ztfalertvalidation.logs import write_failure_log
from ztfalertvalidation.paths import get_ipac_dir, get_night_dir
from ztfalertvalidation.report import (
    build_sections,
    get_programids,
    print_report,
    render_html,
)
from ztfalertvalidation.server import (
    DEFAULT_PORT,
    DEFAULT_RUN_TIME,
    read_run_time,
    serve_reports,
)

logger = logging.getLogger(__name__)

LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """
    Read the arguments of a run

    :param argv: Arguments to read, or those of the command line
    :return: The arguments
    """
    parser = argparse.ArgumentParser(
        description="Compare the alerts of the DZA and IPAC pipelines for a night"
    )
    parser.add_argument("night", help="night to validate, as 'YYYYMMDD'")
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="directory of alerts, taken from ZTF_DATA_DIR by default",
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="download the public IPAC alerts first, unless they are there",
    )
    parser.add_argument(
        "--cleanup",
        action="store_true",
        help="remove the alerts of the night once its report is written",
    )
    parser.add_argument(
        "--check-history",
        action="store_true",
        default=CHECK_HISTORY,
        help="check the columns counting back over the survey, which the two "
        "pipelines do not share",
    )

    return parser.parse_args(argv)


def parse_download_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """
    Read the arguments of a download

    :param argv: Arguments to read, or those of the command line
    :return: The arguments
    """
    parser = argparse.ArgumentParser(
        description="Download the alerts of a night from both pipelines"
    )
    parser.add_argument("night", help="night to download, as 'YYYYMMDD'")
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="directory of alerts, taken from ZTF_DATA_DIR by default",
    )

    pipeline = parser.add_mutually_exclusive_group()
    pipeline.add_argument(
        "--dza-only", action="store_true", help="consume the DZA alerts alone"
    )
    pipeline.add_argument(
        "--ipac-only", action="store_true", help="download the IPAC alerts alone"
    )

    return parser.parse_args(argv)


def download(argv: list[str] | None = None) -> None:
    """
    Download the alerts of a night from the DZA stream and the IPAC archive

    The DZA alerts are consumed first, while their topics still carry the
    night.

    :param argv: Arguments to read, or those of the command line
    :return: None
    """
    args = parse_download_arguments(argv)
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)

    if not args.ipac_only:
        consume_dza_alerts(args.night, args.data_dir)

    if not args.dza_only:
        download_ipac_alerts(args.night, args.data_dir)


def find_alerts(night: str, data_dir: Path | None) -> None:
    """
    Stop with a word about downloading them where the IPAC alerts are missing

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: None
    """
    try:
        get_ipac_dir(night, data_dir)
    except FileNotFoundError as error:
        raise SystemExit(f"{error}. Pass --download to fetch them.") from error


def main(argv: list[str] | None = None) -> None:
    """
    Validate a night, printing the report and writing it as html

    :param argv: Arguments to read, or those of the command line
    :return: None
    """
    args = parse_arguments(argv)
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)

    if args.download:
        download_ipac_alerts(args.night, args.data_dir)

    find_alerts(args.night, args.data_dir)

    sections = build_sections(args.night, args.data_dir, args.check_history)
    print_report(sections, args.night)

    night_dir = get_night_dir(args.night, args.data_dir)

    path = night_dir / f"report_{args.night}.html"
    programids = get_programids(args.night, args.data_dir)
    path.write_text(render_html(sections, args.night, programids), encoding="utf-8")
    logger.info(f"Wrote report to {path}")

    write_failure_log(
        args.night, night_dir / f"failures_{args.night}.csv", args.data_dir
    )

    if args.cleanup:
        remove_alerts(args.night, args.data_dir)


def parse_serve_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """
    Read the arguments of the server

    :param argv: Arguments to read, or those of the command line
    :return: The arguments
    """
    parser = argparse.ArgumentParser(
        description="Serve the report of each night, validating one each day"
    )
    parser.add_argument(
        "--port", type=int, default=DEFAULT_PORT, help="port to serve on"
    )
    parser.add_argument(
        "--at",
        type=read_run_time,
        default=DEFAULT_RUN_TIME,
        help="time of day to validate a night at, as 'HH:MM' in UTC",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="directory of alerts, taken from ZTF_DATA_DIR by default",
    )
    parser.add_argument(
        "--cleanup",
        action="store_true",
        help="remove the alerts of each night once its report is written",
    )

    return parser.parse_args(argv)


def serve(argv: list[str] | None = None) -> None:
    """
    Serve the report of each night, validating the night of each day

    :param argv: Arguments to read, or those of the command line
    :return: None
    """
    args = parse_serve_arguments(argv)
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)

    serve_reports(args.port, args.at, args.data_dir, args.cleanup)
