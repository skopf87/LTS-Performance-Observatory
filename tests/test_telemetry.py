import unittest
from observatory.telemetry import aggregate,datekeys,window
from observatory.history_page import render
import datetime as dt
class TelemetryTest(unittest.TestCase):
    def test_calendar(self):
        self.assertEqual(len(datekeys(dt.date(2026,12,31))),30)
        self.assertEqual(window('2026-12-31')[0],'2026-12-31T00:00:00Z')
    def test_missing_is_null(self):
        s=dict(checks=[],revisions=[],publications=[],links=[],ci_jobs=[])
        r=aggregate(s,{}, {},{},['2026-12-31'],{})
        self.assertIsNone(r['days'][0]['publications'])
        self.assertIsNone(r['days'][0]['accepted_revisions'])
        self.assertIn('Last 30 UTC days',render(r))
    def test_actual_evidence(self):
        s=dict(checks=[{'ts':'2026-12-31T00:00:00Z','payload':{}}],revisions=[],publications=[],links=[],ci_jobs=[])
        r=aggregate(s,{}, {},{},['2026-12-31'],{})
        self.assertEqual(r['days'][0]['raw_verdicts'],1)
        self.assertEqual(r['days'][0]['accepted_revisions'],0)
        self.assertIsNone(r['days'][0]['publications'])
