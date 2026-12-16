"""
Tests for reading the schema the alerts of a pipeline were written with
"""

import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from helpers import NIGHT, build_example

from ztfalertvalidation.paths import get_ipac_dir
from ztfalertvalidation.schema import IPAC_SCHEMA_FILE, get_ipac_fields


class TestSchema(unittest.TestCase):
    """Tests for reading the schema the alerts of a pipeline were written with"""

    def test_the_columns_outlive_the_alerts(self):
        """Test that the columns are described once the alerts are removed"""
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            build_example(data_dir)

            fields = get_ipac_fields(NIGHT, data_dir)

            self.assertTrue((data_dir / NIGHT / IPAC_SCHEMA_FILE).is_file())
            self.assertIn("description", fields.columns)

            shutil.rmtree(get_ipac_dir(NIGHT, data_dir))

            self.assertTrue(fields.equals(get_ipac_fields(NIGHT, data_dir)))
