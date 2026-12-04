"""
Tests for reporting the result of each check
"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from helpers import NIGHT, build_example

from ztfalertvalidation import (
    Section,
    build_summary,
    get_programids,
    render_html,
    write_html_report,
)
from ztfalertvalidation.report import NO_NUMBER, format_number, quadrant_section


class TestReport(unittest.TestCase):
    """Tests for reporting the result of each check"""

    def test_write_html_report(self):
        """Test that a report of a night holds a section per check"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)
            path = data_dir / "report.html"

            write_html_report(NIGHT, path, data_dir)
            page = path.read_text()

            for title in [
                "Alert volume",
                "Quadrant coverage",
                "Asymmetric processing failures",
                "Alert crossmatch",
            ]:
                self.assertIn(title, page)

            self.assertIn("Astrometric precision", page)
            self.assertIn("Alert columns", page)
            self.assertIn("Column agreement", page)
            self.assertIn("Solar system columns", page)
            self.assertIn("History columns", page)
            self.assertIn("Limiting magnitude", page)
            self.assertIn("PSF photometry", page)
            self.assertIn("Aperture photometry", page)
            self.assertIn(NIGHT, page)
            self.assertIn("programid 1", page)

            # each section ends in its take-home message
            self.assertEqual(page.count('class="message"'), 13)

            # the plot is embedded, and nothing is fetched to read the page
            self.assertIn("<svg", page)
            self.assertNotIn("<img", page)
            self.assertNotIn("<script", page)
            self.assertNotIn('src="http', page)

    def test_summary_collects_the_sections(self):
        """Test that the summary holds the night and each section's numbers"""
        sections = [
            Section("First", "", pd.DataFrame(), {"One": "1"}, ""),
            Section("Second", "", pd.DataFrame(), {"Two": "2"}, ""),
        ]

        summary = build_summary(sections, NIGHT)

        self.assertEqual(list(summary.index), ["Night", "One", "Two"])
        self.assertEqual(list(summary["value"]), [NIGHT, "1", "2"])

    def test_render_html_is_self_contained(self):
        """Test that the page needs nothing fetched to read it"""
        section = Section("Only", "Some prose", pd.DataFrame(), {}, "A take-home")
        page = render_html([section], NIGHT, [1])

        self.assertIn("Some prose", page)
        self.assertIn("A take-home", page)
        self.assertNotIn("<script", page)
        self.assertNotIn("<img", page)
        self.assertNotIn("http://", page)

    def test_programids(self):
        """Test that the programs of either pipeline are listed"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)

            self.assertEqual(get_programids(NIGHT, data_dir), [1])

    def test_dead_quadrants_are_not_processed_by_both(self):
        """Test that a quadrant with no alerts at all is not counted as shared"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)

            section = quadrant_section(NIGHT, data_dir)
            table = section.table["quadrants"]

            # one exposure of 64 quadrants, of which rcid 8 and 9 hold alerts
            self.assertEqual(table.loc["quadrants in the night"], 64)
            self.assertEqual(table.loc["with alerts from both pipelines"], 1)
            self.assertEqual(table.loc["with no alerts from either pipeline"], 62)

    def test_agreement_is_colour_coded(self):
        """Test that a column's agreement carries a class the page can colour"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)

            page = data_dir / "report.html"
            write_html_report(NIGHT, page, data_dir)

            self.assertIn('class="agree-', page.read_text())

    def test_unmeasured_number_is_a_dash(self):
        """Test that a number no check measures is a dash the terminal reads"""
        self.assertEqual(format_number(float("nan")), NO_NUMBER)
        self.assertNotIn("&", NO_NUMBER)
