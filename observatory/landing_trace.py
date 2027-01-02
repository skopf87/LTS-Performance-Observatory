"""Extract minimised landing events from a one-off capture of batch job logs. Offline; stdlib only.

extract(lines) is pure: log lines "<iso>Z <message>" -> events with epoch-second t (ms). Log text is
untrusted data: only fixed patterns, integers and a sanitised refusal reason are ever copied out.
A `main_moved` with touching=true also means the plan was made again. Events typed `site_*` belong to
the per-claim (site) landings, not to the group landing of checked [batch] pull requests; their lines reach
the log in bulk, so a site_* `t` is when it was written out, not when it happened. Refusal class "empty":
no output line of the push matched the script's rejected|error|remote: filter.
"""
import argparse, collections, json, re
from datetime import datetime, timezone
from pathlib import Path

LINE = re.compile(r'^\ufeff?(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)Z ?(.*)$')
CONFIG = re.compile(r'^\s*(BATCH_GROUP_MAX|BATCH_GROUP_WAIT|BATCH_LAND_YIELD_CAP|BATCH_LAND_REFUSED_SECONDS|'
                    r'BATCH_LAND_KEEP|BATCH_PUSH_GAP):\s*(\d+)\s*$')
H = r'[0-9a-f]{7,40}'

def epoch(s):
    head, _, frac = s.rstrip('Z').partition('.')
    t = datetime.strptime(head, '%Y-%m-%dT%H:%M:%S').replace(tzinfo=timezone.utc).timestamp()
    return round(t + (float('0.' + frac) if frac else 0), 3)

def classify_refusal(text):
    """(class, sanitised reason or None) for the text after 'refused:'."""
    s = text.strip()
    if not s:
        return 'empty', None
    low = s.lower()
    if re.search(r'fetch first|non-fast-forward', low):
        return 'fetch_first', None
    if re.search(r'cannot lock ref|incorrect old value|failed to update ref', low):
        return 'cannot_lock_ref', None
    if re.search(r'\b429\b', low):
        return 'http_429', None
    if re.search(r'(returned error:|http) ?5\d\d\b', low):
        return 'http_5xx', None
    return 'other', sanitise(s)

def sanitise(s):
    s = re.sub(r'\S*(://|/|@|\.lean)\S*', ' ', s)
    s = re.sub(H, ' ', s)
    return ' '.join(re.sub(r'[^A-Za-z0-9 _:()\[\]-]', ' ', s).split())[:60]

def _ref(m, site):
    cls, why = classify_refusal(m.group(m.lastindex))
    e = {'type': 'site_push_refused' if site else 'refused', 'attempt': int(m.group(1)), 'class': cls}
    if site:
        e['files'] = int(m.group(2)); e['label'] = m.group(3)
    if why:
        e['reason'] = why
    return e

def ev(type, **kw):
    return lambda m: dict(type=type, **kw)

# (regex on the message without its HH:MM:SS prefix, event builder); first match wins
RULES = [(re.compile(p), f) for p, f in [
    (r'^#(\d+): main ' + H + r' and the head read over REST', lambda m: {'type': 'check_start', 'pr': int(m[1])}),
    (r'^#(\d+) checked: it lands with', lambda m: {'type': 'checked', 'pr': int(m[1])}),
    (r'^main moved since the plan \((' + H + r')\.\.' + H + r', nothing the plan read\)',
     lambda m: {'type': 'main_moved', 'touching': False, 'base': m[1][:10]}),
    (r'^main moved since the plan, touching what it read', ev('main_moved', touching=True)),
    (r'^main moved since the plan \(\d+ paths, none of this landing\'s\): the plan is kept', ev('site_main_moved', touching=False)),
    (r'^main moved since the plan \(\d+ paths, none of this landing\'s\): the landing made on', ev('site_main_moved', touching=False)),
    (r'^main moved since the plan, with another landing', ev('site_main_moved', touching=False)),
    (r'^main moved since the plan, on a path of this landing', ev('site_main_moved', touching=True)),
    (r"^the merger's turn: the group \(planned\) waits", ev('yield', kind='waits')),
    (r"^the merger's turn: its opening passed: not pushed, the plan kept", ev('yield', kind='opening_passed')),
    (r"^the merger's turn: its opening passed while the push was prepared", ev('site_yield', kind='opening_passed')),
    (r"^the merger's turn: (waiting for its next group|no opening after)", ev('site_yield', kind='waits')),
    (r'^push gap: the group lands in (\d+)s', lambda m: {'type': 'gap', 'seconds': int(m[1])}),
    (r'^push gap: landing in (\d+)s', lambda m: {'type': 'site_gap', 'seconds': int(m[1])}),
    (r'^group push (\d+) refused:(.*)$', lambda m: _ref(m, False)),
    (r'^push (\d+) refused \((\d+) files, ([a-z]+)\):(.*)$', lambda m: _ref(m, True)),
    (r'^a member was closed, moved or retargeted since the plan', ev('planned_again', reason='member_changed')),
    (r"^members held by the site's reservation", ev('planned_again', reason='path_reservation')),
    (r'^the group planned \d+ times', ev('planned_again', reason='plan_limit_given_up')),
    (r'^a member could not be read', ev('read_failed', what='member')),
    (r"^the lanes' switch on main could not be read", ev('read_failed', what='lanes_switch')),
    (r'^main could not be read to land the group', ev('group_kept')),
    (r'^group of \d+: main could not be read \(refused\)', ev('read_failed', what='main_group_kept')),
    (r'^race retry: main moved', ev('site_race_retry', tried=True)),
    (r'^race retry: not tried \(main could not be read\)', ev('site_race_retry', tried=False)),
    (r'^a group push tried before .*its answer was lost', ev('answer_lost')),
    (r'^a group push tried before .*records are lost', ev('records_lost')),
    (r'^main ' + H + r' read through REST in (\d+)s', lambda m: {'type': 'rest_read', 'seconds': int(m[1])}),
    (r'^main (?:' + H + r' )?(?:not read through REST either|read through REST, but not)', ev('rest_read_failed')),
    (r'^group of (\d+): (\d+) landed in one push \(merged=([01])\)',
     lambda m: {'type': 'group_result', 'size': int(m[1]), 'planned': int(m[2]),
                'landed': int(m[2]) if m[3] == '1' else 0, 'merged': int(m[3])}),
    (r'^\*\*Batch #(\d+)\*\*: (\d+) files passed, but GitHub refused the push to main or could not be read; nothing was merged',
     lambda m: {'type': 'push_failed_report', 'pr': int(m[1]), 'files': int(m[2])}),
    (r'^pass ended after (\d+)s', lambda m: {'type': 'pass_end', 'seconds': int(m[1])}),
]]

# categories for lines that were NOT turned into events (first match wins)
DROPPED = [(n, re.compile(p)) for n, p in [
    ('workflow_script_or_env_echo', r'\x1b\[36|##\[|^\s+[A-Z_0-9]+:'),
    ('main_observe (observer, not a landing)', r'^main observe:'),
    ('lean_check_lines', r'\.lean\b'),
    ('open_batches_map_and_lists', r'open.batch|^\s*open batch'),
    ('site_claim_status (includes claim landing stopped)', r"claim"),
    ('credit_and_purge', r'^(credit|purge)'),
    ('wait_for_next_pass_filing_order', r'wait for the next pass'),
    ('rest_file_reads', r'files read over REST'),
    ('shard_without_site_claims', r'no site claims'),
]]

def parse(line):
    m = LINE.match(line.rstrip('\r\n'))
    if not m:
        return None, None
    return m[1], re.sub(r'^\d\d:\d\d:\d\d ', '', m[2])

def extract(lines):
    events, config = [], None
    for line in lines:
        stamp, msg = parse(line)
        if stamp is None:
            continue
        c = CONFIG.match(msg)
        if c:
            if config is None:
                config = {'t': epoch(stamp), 'type': 'config'}
                events.append(config)
            config.setdefault(c[1], int(c[2]))
            continue
        for rx, build in RULES:
            m = rx.match(msg)
            if m:
                events.append({'t': epoch(stamp), **build(m)})
                break
    return sorted(events, key=lambda e: e['t'])

def dropped_counts(lines):
    out = collections.Counter()
    for line in lines:
        stamp, msg = parse(line)
        if stamp is None:
            out['unparsed'] += 1
        elif not CONFIG.match(msg) and not any(rx.match(msg) for rx, _ in RULES):
            out[next((n for n, rx in DROPPED if rx.search(msg)), 'other')] += 1
    return out

def dump(head, key, rows):
    """Compact JSON, one row per line."""
    body = ',\n'.join(json.dumps(r, separators=(',', ':')) for r in rows)
    return json.dumps(head, separators=(',', ':'))[:-1] + ',\n"%s":[\n%s\n]}\n' % (key, body)

def dump_run(head, jobs):
    blocks = []
    for j in jobs:
        meta = {k: v for k, v in j.items() if k != 'events'}
        blocks.append(dump(meta, 'events', j['events']).rstrip('\n'))
    return json.dumps(head, separators=(',', ':'))[:-1] + ',\n"jobs":[\n%s\n]}\n' % ',\n'.join(blocks)

def main_pushes(activity, rows):
    commits = {r[0]: r for r in rows}
    out = []
    for stamp, kind, before, after, actor in sorted(activity, key=lambda a: a[0]):
        chain, sha = [], after
        while sha != before and sha in commits and len(chain) < 2000:
            chain.append(commits[sha])
            sha = commits[sha][2][0] if commits[sha][2] else None
        walked = sha == before
        batch = [c for c in chain if c[3] == 'batch']
        out.append({'t': epoch(stamp), 'kind': kind, 'after': after,
                    'class': commits[after][3] if after in commits and commits[after][3] != 'other' else None,
                    'listed': after in commits, 'is_bot': actor.endswith('[bot]'),
                    'first_parent_commits': len(chain) if walked else None,
                    'batch_commits': len(batch) if walked else None,
                    'batch_files': sum(c[4] for c in batch) if walked and all(isinstance(c[4], int) for c in batch) else None})
    return out

def run(capture, out):
    capture, out = Path(capture), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    load = lambda n: json.loads((capture / n).read_text())
    meta = load('jobs.json')
    runs = {r['id']: r for r in meta['runs']}
    lanes = []
    for rid, jobs in meta['jobs'].items():
        for j in jobs:
            m = re.fullmatch(r'batch \(site-(\d+)\)', j['name'])
            if m and j.get('started_at'):
                lanes.append({'lane': int(m[1]), 'run': int(rid), 'job': j['id'], 'started': epoch(j['started_at']),
                              'completed': epoch(j['completed_at']) if j.get('completed_at') else None})
    lanes.sort(key=lambda x: (x['started'], x['job']))
    rows = []
    for role in ('reference', 'holdout'):
        rid = meta[role]
        jobs, dropped = [], collections.Counter()
        for j in meta['jobs'][str(rid)]:
            m = re.fullmatch(r'batch \((\d+)\)', j['name'])
            f = capture / ('lines-%d-%d.txt' % (rid, j['id']))
            if not m:
                if f.exists():
                    dropped['logs_of_non_shard_jobs (files)'] += 1
                continue
            lines = f.read_text(errors='replace').split('\n') if f.exists() else []
            if lines and not lines[-1]:
                lines.pop()
            dropped += dropped_counts(lines)
            jobs.append({'shard': int(m[1]), 'job': j['id'], 'captured': f.exists(), 'conclusion': j.get('conclusion'),
                         'started': epoch(j['started_at']), 'completed': epoch(j['completed_at']), 'events': extract(lines)})
        jobs.sort(key=lambda j: j['shard'])
        head = {'schema': 2, 'run': rid, 'role': role, 'basis': 'observed', 'site_event_times': 'log flush times', 'dropped_lines': dict(sorted(dropped.items())),
                'site_lanes': lanes}
        (out / ('landing-%d.json' % rid)).write_text(dump_run(head, jobs))
        c = load('commits-%d.json' % rid)
        rows.append(c)
    coverage = [[min(epoch(r[1]) for r in c['rows']), max(epoch(r[1]) for r in c['rows'])] for c in rows if c['rows']]
    pushes = main_pushes(load('activity.json'), [r for c in rows for r in c['rows']])
    head = {'schema': 1, 'ref': 'main', 'basis': {'t,kind,after,is_bot': 'observed', 'class,batch_*': 'reconstructed'},
            'commit_list_coverage': coverage}
    (out / 'main-pushes.json').write_text(dump(head, 'pushes', pushes))

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('capture_dir'); p.add_argument('out_dir')
    a = p.parse_args(argv)
    run(a.capture_dir, a.out_dir)

if __name__ == '__main__':
    main()
