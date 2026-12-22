"""
Tests for removing the alerts of a night
"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from helpers import NIGHT, build_example

from ztfalertvalidation.cleanup import (
    remove_alerts,
    remove_empty_night,
    remove_failed_night,
)
from ztfalertvalidation.cli import main
from ztfalertvalidation.paths import (
    DZA_DIR_NAME,
    IPAC_DIR_PATTERN,
    IPAC_DIR_PREFIX,
    get_dza_dir,
)


class TestCleanup(unittest.TestCase):
    """Tests for removing the alerts of a night"""

    def test_cleanup_keeps_everything_built_from_the_alerts(self):
        """Test that a cleaned up night keeps its report, log and tables"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)

            main([NIGHT, "--data-dir", str(data_dir)])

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

    def test_keeping_the_alerts_leaves_them_where_they_are(self):
        """Test that a run asked to keep the alerts removes nothing"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)

            main([NIGHT, "--data-dir", str(data_dir), "--keep-alerts"])

            self.assertNotEqual(list(get_dza_dir(NIGHT, data_dir).glob("*.avro")), [])

    def test_cleanup_keeps_whatever_is_not_an_alert(self):
        """Test that a directory holding anything else is left where it is"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)

            alert_dir = get_dza_dir(NIGHT, data_dir)
            kept = alert_dir / "notes.txt"
            kept.write_text("not an alert")
            (alert_dir / "rc00").mkdir()

            main([NIGHT, "--data-dir", str(data_dir)])

            self.assertEqual(list(alert_dir.glob("*.avro")), [])
            self.assertTrue(kept.is_file())
            self.assertTrue((alert_dir / "rc00").is_dir())

    def test_cleanup_takes_the_directories_of_the_night_alone(self):
        """Test that the alerts of another night are left where they are"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)

            other = data_dir / NIGHT / f"{IPAC_DIR_PREFIX}19990101"
            other.mkdir()
            (other / "1.avro").write_text("another night")

            remove_alerts(NIGHT, data_dir)

            night_dir = data_dir / NIGHT

            self.assertFalse((night_dir / DZA_DIR_NAME).exists())
            self.assertFalse((night_dir / f"{IPAC_DIR_PREFIX}{NIGHT}").exists())
            self.assertTrue((other / "1.avro").is_file())

    def test_a_night_left_empty_is_cleared(self):
        """Test that an empty night goes, and one holding anything stays"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            night_dir = data_dir / NIGHT
            (night_dir / DZA_DIR_NAME).mkdir(parents=True)

            remove_empty_night(NIGHT, data_dir)

            self.assertFalse(night_dir.exists())

            (night_dir / DZA_DIR_NAME).mkdir(parents=True)
            (night_dir / DZA_DIR_NAME / "1.avro").touch()

            remove_empty_night(NIGHT, data_dir)

            self.assertTrue(night_dir.is_dir())

    def test_a_failed_night_takes_its_alerts_with_it(self):
        """Test that the alerts of a failed run go, and its report stays"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            night_dir = data_dir / NIGHT
            ipac_dir = night_dir / f"{IPAC_DIR_PREFIX}{NIGHT}"
            (night_dir / DZA_DIR_NAME).mkdir(parents=True)
            ipac_dir.mkdir()
            (night_dir / DZA_DIR_NAME / "1.avro").touch()
            (ipac_dir / "2.avro").touch()

            remove_failed_night(NIGHT, data_dir)

            self.assertFalse(night_dir.exists())

            (night_dir / DZA_DIR_NAME).mkdir(parents=True)
            (night_dir / DZA_DIR_NAME / "1.avro").touch()
            report = night_dir / f"report_{NIGHT}.html"
            report.touch()

            remove_failed_night(NIGHT, data_dir)

            self.assertTrue(report.is_file())
            self.assertFalse((night_dir / DZA_DIR_NAME).exists())

    def test_a_failed_night_takes_its_caches_with_it(self):
        """Test that the night of a run which never reported is cleared"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            night_dir = data_dir / NIGHT
            (night_dir / DZA_DIR_NAME).mkdir(parents=True)
            (night_dir / DZA_DIR_NAME / "1.avro").touch()
            (night_dir / "dza.parquet").touch()
            (night_dir / "ipac_schema.json").touch()

            remove_failed_night(NIGHT, data_dir)

            self.assertFalse(night_dir.exists())
