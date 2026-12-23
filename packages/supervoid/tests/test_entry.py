import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
from supervoid.cli import main


class EntryTests(unittest.TestCase):
    def test_forwards_arguments(self):
        with patch("supervoid_engine_dev.cli.main", return_value=0) as delegate:
            self.assertEqual(main(["status"]), 0)
            delegate.assert_called_once_with(["status"])

    def test_preserves_failure(self):
        with patch("supervoid_engine_dev.cli.main", return_value=2):
            self.assertEqual(main(["invalid"]), 2)

    def test_version(self):
        out = io.StringIO()
        with patch("supervoid.cli.version", return_value="0.2.0"), redirect_stdout(out):
            self.assertEqual(main(["--version"]), 0)
        self.assertEqual(out.getvalue().strip(), "supervoid 0.2.0")

    def test_help(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["--help"]), 0)
        self.assertIn("usage: supervoid", out.getvalue())
