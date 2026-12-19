"""
Validating one night, from the alerts of both pipelines to its report
"""

from pathlib import Path

from ztfalertvalidation.cleanup import remove_alerts
from ztfalertvalidation.download import download_ipac_alerts
from ztfalertvalidation.kafka import consume_dza_alerts
from ztfalertvalidation.logs import write_failure_log
from ztfalertvalidation.paths import get_night_dir
from ztfalertvalidation.report import write_html_report
from ztfalertvalidation.server.reports import FAILURE_NAME, REPORT_NAME


def validate_night(
    night: str, data_dir: Path | None = None, cleanup: bool = False
) -> None:
    """
    Download a night from both pipelines, and write its report and failures

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :param cleanup: Remove the alerts once the report is written
    :return: None
    """
    consume_dza_alerts(night, data_dir)
    download_ipac_alerts(night, data_dir)

    night_dir = get_night_dir(night, data_dir)

    write_html_report(night, night_dir / REPORT_NAME.format(night=night), data_dir)
    write_failure_log(night, night_dir / FAILURE_NAME.format(night=night), data_dir)

    if cleanup:
        remove_alerts(night, data_dir)
