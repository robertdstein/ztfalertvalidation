"""
Tests for the command line entry point
"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from helpers import NIGHT, build_example

from ztfalertvalidation.cli import main, parse_arguments


class TestCli(unittest.TestCase):
    """Tests for the command line entry point"""

    def test_arguments(self):
        """Test that a night is enough to run"""
        args = parse_arguments([NIGHT])

        self.assertEqual(args.night, NIGHT)
        self.assertIsNone(args.data_dir)
        self.assertFalse(args.download)
        self.assertFalse(args.check_history)

    def test_main_writes_a_report(self):
        """Test that a run writes the report beside the alerts of the night"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)

            main([NIGHT, "--data-dir", str(data_dir)])

            report = data_dir / NIGHT / f"report_{NIGHT}.html"
            self.assertIn("ZTF alert validation", report.read_text())

    def test_missing_alerts_suggest_downloading(self):
        """Test that a night with no IPAC alerts says how to fetch them"""
        with TemporaryDirectory() as temp_dir:
            (Path(temp_dir) / NIGHT).mkdir()

            with self.assertRaises(SystemExit) as stop:
                main([NIGHT, "--data-dir", temp_dir])

            self.assertIn("--download", str(stop.exception))
