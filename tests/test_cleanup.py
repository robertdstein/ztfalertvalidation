"""
Tests for removing the alerts of a night
"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from helpers import NIGHT, build_example

from ztfalertvalidation.cli import main
from ztfalertvalidation.paths import DZA_DIR_NAME, IPAC_DIR_PATTERN, get_dza_dir


class TestCleanup(unittest.TestCase):
    """Tests for removing the alerts of a night"""

    def test_cleanup_keeps_everything_built_from_the_alerts(self):
        """Test that a cleaned up night keeps its report, log and tables"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)

            main([NIGHT, "--data-dir", str(data_dir), "--cleanup"])

            night_dir = data_dir / NIGHT

            self.assertFalse((night_dir / DZA_DIR_NAME).exists())
            self.assertEqual(list(night_dir.glob(IPAC_DIR_PATTERN)), [])

            for name in (
                f"report_{NIGHT}.html",
                f"failures_{NIGHT}.csv",
                "dza.parquet",
                "ipac.parquet",
            ):
                self.assertTrue((night_dir / name).is_file(), name)

    def test_cleanup_keeps_whatever_is_not_an_alert(self):
        """Test that a directory holding anything else is left where it is"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)

            alert_dir = get_dza_dir(NIGHT, data_dir)
            kept = alert_dir / "notes.txt"
            kept.write_text("not an alert")
            (alert_dir / "rc00").mkdir()

            main([NIGHT, "--data-dir", str(data_dir), "--cleanup"])

            self.assertEqual(list(alert_dir.glob("*.avro")), [])
            self.assertTrue(kept.is_file())
            self.assertTrue((alert_dir / "rc00").is_dir())

            self.assertEqual(list((data_dir / NIGHT).glob(IPAC_DIR_PATTERN)), [])
