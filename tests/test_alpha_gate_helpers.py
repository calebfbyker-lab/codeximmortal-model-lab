import importlib.util
from pathlib import Path
import tempfile
import unittest
import zipfile

PATH = Path(__file__).resolve().parents[1] / "scripts/validate_windows_alpha.py"
spec = importlib.util.spec_from_file_location("alpha_gate", PATH)
gate = importlib.util.module_from_spec(spec); spec.loader.exec_module(gate)


class GateHelperTests(unittest.TestCase):
    def test_junit_counts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tests.xml"
            path.write_text('<testsuites><testsuite><testcase/><testcase><skipped/></testcase><testcase><failure/></testcase><testcase><error/></testcase></testsuite></testsuites>')
            self.assertEqual(gate.junit_counts(path), {"tests": 4, "failures": 1, "errors": 1, "skipped": 1})

    def test_empty_junit_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tests.xml"; path.write_text("<testsuites/>")
            with self.assertRaises(ValueError):
                gate.junit_counts(path)

    def test_archive_escape_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "source.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("../escape.txt", "bad")
            with self.assertRaises(ValueError):
                gate.extract_source(archive, Path(directory) / "extract")

    def test_safe_archive_extracts(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "source.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("src/example.py", "x = 1")
            gate.extract_source(archive, Path(directory) / "extract")
            self.assertEqual((Path(directory) / "extract/src/example.py").read_text(), "x = 1")


if __name__ == "__main__":
    unittest.main()
