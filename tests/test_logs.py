"""
Tests for logging the quadrants only one pipeline processed
"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from helpers import NIGHT, build_example

from ztfalertvalidation.logs import COLUMNS, build_failure_table, write_failure_log


class TestLogs(unittest.TestCase):
    """Tests for logging the quadrants only one pipeline processed"""

    def test_failure_table(self):
        """Test that a quadrant one pipeline missed is a row naming it"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)

            table = build_failure_table(NIGHT, data_dir)

            self.assertEqual(list(table.columns), COLUMNS)
            self.assertEqual(len(table), 1)

            row = table.iloc[0]
            self.assertEqual(row["night"], NIGHT)
            self.assertEqual(row["rcid"], 9)
            self.assertEqual(row["pid"], 12)
            self.assertEqual(row["missing_from"], "DZA")
            self.assertEqual(row["n_dza"], 0)

    def test_written_csv_reads_back(self):
        """Test that the file written is the table, read by anything else"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)
            path = data_dir / "failures.csv"

            write_failure_log(NIGHT, path, data_dir)
            table = pd.read_csv(path)

            self.assertEqual(list(table.columns), COLUMNS)
            self.assertEqual(len(table), 1)
