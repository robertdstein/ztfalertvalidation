"""
Command line entry point for validating a night
"""

import argparse
import logging
from pathlib import Path

from ztfalertvalidation.download import download_ipac_alerts
from ztfalertvalidation.report import (
    build_sections,
    get_programids,
    print_report,
    render_html,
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
        "--html",
        type=Path,
        help="path of the report, 'report_<night>.html' by default",
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="download the public IPAC alerts first, unless they are there",
    )
    parser.add_argument("--quiet", action="store_true", help="do not print the report")

    return parser.parse_args(argv)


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

    sections = build_sections(args.night, args.data_dir)

    if not args.quiet:
        print_report(sections, args.night)

    path = args.html or Path(f"report_{args.night}.html")
    programids = get_programids(args.night, args.data_dir)
    path.write_text(render_html(sections, args.night, programids))

    logger.info(f"Wrote report to {path}")
