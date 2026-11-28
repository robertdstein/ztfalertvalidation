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

    def test_main_writes_a_report(self):
        """Test that a run writes the report it printed"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)
            path = data_dir / "report.html"

            main([NIGHT, "--data-dir", str(data_dir), "--html", str(path), "--quiet"])

            self.assertIn("ZTF alert validation", path.read_text())
