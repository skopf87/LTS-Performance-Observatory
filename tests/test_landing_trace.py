import json, unittest
from collections import Counter
from pathlib import Path

from observatory import landing_calibration as cal
from observatory.landing_trace import classify_refusal, extract, main_pushes

DIR = Path(__file__).resolve().parents[1] / 'benchmarks/publisher/calibration'
A, B = 'a' * 40, 'b' * 10

def line(msg, sec=0, clock=True):
    return '2027-01-01T16:00:%02d.1234567Z %s%s' % (sec, '16:00:00 ' if clock else '', msg)

CASES = [
    ('#7: main abc1234def56 and the head read over REST', {'type': 'check_start', 'pr': 7}),
    ("#7 checked: it lands with the loop's next group", {'type': 'checked', 'pr': 7}),
    ('main moved since the plan (%s..%s, nothing the plan read): the chain made again on it' % (B, B), {'type': 'main_moved', 'touching': False, 'base': B}),
    ('main moved since the plan, touching what it read: planned again', {'type': 'main_moved', 'touching': True}),
    ("main moved since the plan (31 paths, none of this landing's): the plan is kept", {'type': 'site_main_moved', 'touching': False}),
    ("the merger's turn: the group (planned) waits for its next", {'type': 'yield', 'kind': 'waits'}),
    ("the merger's turn: its opening passed: not pushed, the plan kept", {'type': 'yield', 'kind': 'opening_passed'}),
    ("the merger's turn: its opening passed while the push was prepared: not pushed", {'type': 'site_yield'}),
    ('push gap: the group lands in 33s', {'type': 'gap', 'seconds': 33}),
    ('push gap: landing in 7s', {'type': 'site_gap', 'seconds': 7}),
    ('group push 3 refused:  ! [rejected] %s -> main (fetch first) error: x' % A, {'type': 'refused', 'attempt': 3, 'class': 'fetch_first'}),
    ('group push 4 refused: ', {'type': 'refused', 'attempt': 4, 'class': 'empty'}),
    ('push 2 refused (43 files, transient): exit 124', {'type': 'site_push_refused', 'files': 43, 'class': 'other'}),
    ('a member was closed, moved or retargeted since the plan: planned again', {'type': 'planned_again', 'reason': 'member_changed'}),
    ('a member could not be read: the plan kept, read again', {'type': 'read_failed', 'what': 'member'}),
    ('main could not be read to land the group of 3: kept, checked, for its next try (1)', {'type': 'group_kept'}),
    ('main 3315badbe3d3 read through REST in 67s (.github/lanes-main-rest)', {'type': 'rest_read', 'seconds': 67}),
    ('main not read through REST either: lane main: not read', {'type': 'rest_read_failed'}),
    ('a group push tried before (%s) is on main: its answer was lost' % B, {'type': 'answer_lost'}),
    ('group of 7: 6 landed in one push (merged=0)', {'type': 'group_result', 'size': 7, 'planned': 6, 'landed': 0, 'merged': 0}),
    ('pass ended after 2706s: the open batches are read again', {'type': 'pass_end', 'seconds': 2706}),
]

class ExtractTests(unittest.TestCase):
    def test_each_event_type(self):
        for msg, want in CASES:
            got = extract([line(msg)])
            self.assertEqual(len(got), 1, msg)
            self.assertEqual({k: got[0].get(k) for k in want}, want, msg)
            self.assertEqual(got[0]['t'], 1798819200.123, msg)

    def test_report_config_and_noise(self):
        got = extract([line('**Batch #9**: 2 files passed, but GitHub refused the push to main or could not be read; nothing was merged.', clock=False),
                       line('  BATCH_GROUP_MAX: 12', 1, False), line('  BATCH_GROUP_WAIT: 900', 2, False),
                       line('proofs/x.lean: accepted', 3, False), 'not a log line'])
        self.assertEqual([e['type'] for e in got], ['push_failed_report', 'config'])
        self.assertEqual((got[0]['pr'], got[0]['files']), (9, 2))
        self.assertEqual((got[1]['BATCH_GROUP_MAX'], got[1]['BATCH_GROUP_WAIT']), (12, 900))

    def test_refusal_classes_and_sanitising(self):
        for text, cls in (("! [remote rejected] x -> main (cannot lock ref 'refs/heads/main')", 'cannot_lock_ref'),
                          ('error: RPC failed; HTTP 429 curl 22 The requested URL returned error: 429', 'http_429'),
                          ('error: The requested URL returned error: 503', 'http_5xx'), ('  ', 'empty')):
            self.assertEqual(classify_refusal(text)[0], cls, text)
        cls, why = classify_refusal('remote: error for someone@example.org on proofs/a.lean https://x.y/z ' + 'q ' * 60)
        self.assertEqual(cls, 'other')
        self.assertLessEqual(len(why), 60)
        for bad in ('@', '.lean', 'http', '/'):
            self.assertNotIn(bad, why)

    def test_main_pushes_walks_first_parents(self):
        rows = [['c2', '2027-01-01T00:00:02Z', ['c1'], 'batch', 3], ['c1', '2027-01-01T00:00:01Z', ['c0', 'h'], 'batch', 2]]
        got = main_pushes([['2027-01-01T00:00:03Z', 'push', 'c0', 'c2', 'x[bot]'],
                           ['2027-01-01T00:00:04Z', 'pr_merge', 'c2', 'zz', 'someone']], rows)
        self.assertEqual((got[0]['class'], got[0]['first_parent_commits'], got[0]['batch_files'], got[0]['is_bot']), ('batch', 2, 5, True))
        self.assertEqual((got[1]['class'], got[1]['first_parent_commits'], got[1]['is_bot']), (None, None, False))
        self.assertNotIn('someone', json.dumps(got))

class CommittedFileTests(unittest.TestCase):
    def test_counts(self):
        want = {53157679363: (102, 18, 9, {'fetch_first': 52, 'empty': 53, 'cannot_lock_ref': 37, 'http_429': 2, 'other': 1}),
                53168461729: (90, 21, 0, {'fetch_first': 42, 'empty': 20, 'cannot_lock_ref': 14, 'http_429': 3})}
        for run, (checked, landed, given, refused) in want.items():
            data = json.loads((DIR / ('landing-%d.json' % run)).read_text())
            ev = [e for j in data['jobs'] for e in j['events']]
            self.assertEqual(len(data['jobs']), 14)
            self.assertEqual(sum(e['type'] == 'checked' for e in ev), checked)
            self.assertEqual(Counter(e['merged'] for e in ev if e['type'] == 'group_result'), Counter({1: landed, 0: given}))
            self.assertEqual(Counter(e['class'] for e in ev if e['type'] == 'refused'), Counter(refused))
        self.assertEqual(len(json.loads((DIR / 'main-pushes.json').read_text())['pushes']), 800)

    def test_observations_rebuild_and_are_tagged(self):
        old = DIR.parent / 'trace-53157679363.json'
        stored = (DIR / 'observations.json').read_text()
        self.assertEqual(cal.dumps(cal.build(DIR, old)), stored)
        data = json.loads(stored)
        for run in data['runs'].values():
            for name, o in run['observations'].items():
                self.assertIn(o['basis'], ('observed', 'reconstructed', 'assumed'), name)
        rec = data['reconciliation_reference']
        self.assertEqual([rec[k]['new'] for k in ('attempts', 'landed', 'refused', 'main', 'near20_main', 'checked', 'unique_checked')],
                         [163, 18, 145, 89, 72, 102, 99])

    def test_privacy(self):
        for f in DIR.glob('*.json'):
            text = f.read_text()
            self.assertNotIn('@', text, f.name)
            self.assertNotIn('.lean', text, f.name)

if __name__ == '__main__':
    unittest.main()
