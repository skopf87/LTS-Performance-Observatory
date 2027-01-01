import unittest
from observatory.batch_calibration import extract
from observatory.batch_snapshot import verify
from tempfile import TemporaryDirectory
from pathlib import Path
class CalibrationTest(unittest.TestCase):
    def test_extract_only_explicit_total(self):
        row=[1,'head',2,3]+['']*8+['lint=1 total=2.5']
        self.assertEqual(extract([row])[0]['checker_seconds'],2.5)
        row[12]='lint=1'
        self.assertEqual(extract([row]),[])
    def test_missing_manifest_fails(self):
        with TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):verify(Path(d))
