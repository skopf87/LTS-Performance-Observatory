"""Calibration observations from the minimised landing files (reference and holdout kept separate).

Reads only landing-<run>.json and main-pushes.json (the reconciliation section also reads the older
committed trace). Every observation carries basis observed | reconstructed | assumed. Offline.
"""
import argparse, bisect, collections, json, math, statistics
from datetime import datetime, timezone
from pathlib import Path

ANCHORS = ('main_moved', 'gap', 'yield', 'rest_read')
LANDING = ANCHORS + ('refused', 'planned_again', 'rest_read_failed', 'read_failed')
RACE = ('fetch_first', 'cannot_lock_ref')
MAX_ATTEMPT_S = 400     # a longer delta is not taken as one attempt (assumed)
NEAR_S = 20

def quantile(v, q):
    v = sorted(v)
    k = (len(v) - 1) * q
    lo = math.floor(k)
    return v[lo] + (v[min(lo + 1, len(v) - 1)] - v[lo]) * (k - lo)

def dist(v, extra=()):
    if not v:
        return {'n': 0}
    d = {'n': len(v), 'min': min(v), 'p25': quantile(v, .25), 'median': quantile(v, .5), 'p75': quantile(v, .75),
         'iqr': quantile(v, .75) - quantile(v, .25), 'p90': quantile(v, .9), 'max': max(v), 'mean': statistics.fmean(v),
         'sum': sum(v)}
    d.update({'p%d' % p: quantile(v, p / 100) for p in extra})
    return {k: round(x, 2) for k, x in d.items()}

def groups_of(job):
    """Walk one shard: each group = its checked members, landing events, and result (None: job ended first)."""
    groups, checked, events, reports, prior = [], [], [], [], None
    last_work = None
    for e in job['events']:
        t = e['type']
        if t == 'checked':
            checked.append(e); events = []; last_work = e['t']
        elif t in ('check_start', 'pass_end') or t.startswith('site_'):
            if t == 'check_start':
                events = []
            if not any(x['type'] in ('refused', 'gap', 'yield') for x in events):
                last_work = e['t']
        elif t in LANDING:
            if checked:
                events.append(e)
        elif t == 'group_result':
            g = {'shard': job['shard'], 'members': checked, 'events': events, 'result': e, 'before': last_work}
            groups.append(g)
            checked, events = [], []
            last_work = e['t']
    if checked:
        groups.append({'shard': job['shard'], 'members': checked, 'events': events, 'result': None, 'before': last_work})
    return groups

def attempt_estimate(shard_events, e, with_refusals):
    """Seconds from the last anchor event before e (a gap's own sleep removed) to e, else None. Upper bound."""
    kinds = ANCHORS + (('refused',) if with_refusals else ())
    for a in reversed(shard_events):
        if a['t'] < e['t'] and a['type'] in kinds:
            start = a['t'] + (a['seconds'] if a['type'] == 'gap' else 0)
            d = e['t'] - start
            return (d, start) if 0 <= d < MAX_ATTEMPT_S else (None, None)
    return None, None

def push_class(p):
    if p['class']:
        return p['class']
    if p['kind'] == 'pr_merge':
        return 'pr_merge'
    return 'other' if p['listed'] else 'unknown'

def analyse(run, pushes):
    jobs = run['jobs']
    obs = {}
    def put(name, basis, value, note=None):
        obs[name] = {'basis': basis, 'value': value, **({'note': note} if note else {})}
    every = [dict(e, shard=j['shard']) for j in jobs for e in j['events']]
    of = lambda t: [e for e in every if e['type'] == t]
    groups = [g for j in jobs for g in groups_of(j)]
    done = [g for g in groups if g['result']]
    landed = [g for g in done if g['result']['merged']]
    given = [g for g in done if not g['result']['merged']]
    refused, checked = of('refused'), of('checked')
    last_event = {j['shard']: max((e['t'] for e in j['events']), default=None) for j in jobs}
    shard_events = {j['shard']: j['events'] for j in jobs}

    put('config', 'observed', sorted({json.dumps({k: v for k, v in e.items() if k not in ('t', 'type', 'shard')}, sort_keys=True)
                                      for e in of('config')}))
    put('config.BATCH_PUSH_GAP', 'assumed', None, 'not printed in any captured env block; only the waits it caused are seen')
    ptimes = [p['t'] for p in pushes]
    own, used, ambiguous = [], set(), 0
    for g in sorted(landed, key=lambda g: g['result']['t']):
        t, n = g['result']['t'], g['result']['landed']
        cand = [i for i in range(bisect.bisect_left(ptimes, t - 30), bisect.bisect_right(ptimes, t + 2))
                if i not in used and pushes[i]['kind'] == 'push' and pushes[i]['class'] in ('batch', None)
                and (pushes[i]['batch_commits'] in (None, n) if pushes[i]['class'] else not pushes[i]['listed'])]
        if not cand:
            continue
        ambiguous += len(cand) > 1
        best = min(cand, key=lambda i: (pushes[i]['class'] != 'batch', abs(t - pushes[i]['t'])))
        used.add(best); own.append((g, pushes[best]))
    proven = [(g, p) for g, p in own if p['class'] == 'batch' and p['batch_commits'] == g['result']['landed']]

    attempts_logged = [len([e for e in g['events'] if e['type'] == 'refused']) + g['result']['merged'] for g in done]
    put('counts', 'observed', {
        'shards': len(jobs), 'shards_with_checks': sum(any(e['type'] == 'check_start' for e in j['events']) for j in jobs),
        'shards_with_a_checked_batch': len({e['shard'] for e in checked}),
        'shards_not_success': {str(j['shard']): j['conclusion'] for j in jobs if j['conclusion'] != 'success'},
        'check_starts': len(of('check_start')), 'checked_events': len(checked), 'unique_prs_checked': len({e['pr'] for e in checked}),
        'groups_finished': len(done), 'groups_landed': len(landed), 'groups_given_up_merged0': len(given),
        'groups_unfinished_at_job_end': len(groups) - len(done),
        'members_landed': sum(g['result']['landed'] for g in done),
        'members_abandoned_merged0': sum(g['result']['size'] for g in given),
        'members_unfinished': sum(len(g['members']) for g in groups if not g['result']),
        'push_failed_reports': len(of('push_failed_report')),
        'push_failed_report_files': sum(e['files'] for e in of('push_failed_report')),
        'push_attempts': len(refused) + len(landed), 'refused': len(refused),
        'refused_by_class': dict(sorted(collections.Counter(e['class'] for e in refused).items())),
        'attempt_success_ratio': round(len(landed) / (len(refused) + len(landed)), 4),
        'site_push_refused': len(of('site_push_refused'))},
        'push_attempts = refused lines + merged=1 results (a successful push prints no line of its own)')
    put('group_members_match_result_size', 'reconstructed', sum(len(g['members']) == g['result']['size'] for g in done),
        'groups (of groups_finished) whose checked PRs since the previous result equal the printed size')
    put('files_landed', 'reconstructed', {
        'groups_matched_to_a_main_push': len(own), 'groups_with_more_than_one_candidate_push': ambiguous,
        'groups_proven_by_batch_commit_count': len(proven), 'members_in_proven_groups': sum(p['batch_commits'] for _, p in proven),
        'files_in_proven_groups': sum(p['batch_files'] or 0 for _, p in proven)},
        'files only for groups inside the truncated commit list; not a run total')
    put('attempts_per_landed_group', 'observed', dist([a for a, g in zip(attempts_logged, done) if g['result']['merged']]))
    put('attempts_per_given_up_group', 'observed', dist([a for a, g in zip(attempts_logged, done) if not g['result']['merged']]))

    lo, up, lo_ok = [], [], collections.Counter()
    for g in done:
        t = g['result']['t']
        first = g['events'][0]['t'] if g['events'] else t
        lo.append(t - first); up.append(t - g['before']); lo_ok['no_landing_event'] += not g['events']
    put('landing_episode_s.from_first_landing_event', 'reconstructed', dist(lo),
        'lower bound: planning before the first message is not seen; %d groups printed no landing event (0 s)' % lo_ok['no_landing_event'])
    put('landing_episode_s.from_previous_work_event', 'reconstructed', dist(up),
        'upper bound: from the last check/pass/site event before the first landing message')
    for label, sel in (('landed', 1), ('given_up', 0)):
        put('landing_episode_s.%s' % label, 'reconstructed', dist([u for u, g in zip(up, done) if g['result']['merged'] == sel]), 'upper bound')

    between = collections.defaultdict(list)
    for g in groups:
        r = [e for e in g['events'] if e['type'] == 'refused']
        for a, b in zip(r, r[1:]):
            between[b['class']].append(b['t'] - a['t'])
    put('between_refusals_of_a_group_s', 'observed', {k: dist(v) for k, v in sorted(between.items())}, 'keyed by the later refusal class')

    attempts = [(e, e['class']) for e in refused] + [(dict(g['result'], shard=g['shard']), 'landed') for g in landed]
    for name, with_ref, note in (
            ('attempt_s.since_anchor', False, 'UPPER-BOUND reconstruction: time minus the last main_moved/gap(+its sleep)/yield/rest_read of the shard, if < %d s; includes member re-reads, reservation and sleeps'),
            ('attempt_s.since_anchor_or_refusal', True, 'tighter upper bound: a previous refusal also starts the clock (still includes its back-off sleep); < %d s')):
        by = collections.defaultdict(list); miss = collections.Counter()
        for e, cls in attempts:
            d, _ = attempt_estimate(shard_events[e['shard']], e, with_ref)
            (by[cls].append(d) if d is not None else miss.update([cls]))
        put(name, 'reconstructed', {'by_outcome': {k: dist(v) for k, v in sorted(by.items())}, 'no_estimate': dict(miss)}, note % MAX_ATTEMPT_S)
    since_any = []
    for e in refused:
        if e['class'] != 'empty':
            continue
        prev = [a['t'] for a in shard_events[e['shard']] if a['t'] < e['t'] and a['type'] in LANDING + ('check_start', 'checked')]
        since_any.append(e['t'] - prev[-1])
    put('empty_refusal_s_since_previous_event', 'observed', dict(dist(since_any),
        in_150_to_180_s=sum(150 <= d <= 180 for d in since_any), below_150_s=sum(d < 150 for d in since_any), above_180_s=sum(d > 180 for d in since_any)),
        'empty = no output line matched rejected|error|remote: (timeout 150 kill, or another message); about 150 s or more is read as a hung push (assumed), shorter ones are not explained')

    check, missing, starts_gap = [], 0, []
    for j in jobs:
        open_ = {}
        cs = [e for e in j['events'] if e['type'] == 'check_start']
        starts_gap += [b['t'] - a['t'] for a, b in zip(cs, cs[1:])]
        for e in j['events']:
            if e['type'] == 'check_start':
                missing += e['pr'] in open_; open_[e['pr']] = e['t']
            elif e['type'] == 'checked' and e['pr'] in open_:
                check.append(e['t'] - open_.pop(e['pr']))
        missing += len(open_)
    put('check_s', 'observed', dist(check, (95, 99)), 'check_start to checked of the same PR on the same shard')
    put('check_starts_without_checked', 'observed', missing)
    put('checked_without_check_start', 'observed', len(checked) - len(check),
        'check_start is only the line printed when the head is read over REST; other checks print none')
    put('check_start_interval_s', 'observed', dist(starts_gap), 'includes landing, site claims and pass restarts')

    work = ('check_start', 'checked')   # a check that did not read the head over REST prints no check_start
    active = {s: (next(e['t'] for e in v if e['type'] in work), last_event[s])
              for s, v in shard_events.items() if any(e['type'] in work for e in v)}
    total_active = sum(b - a for a, b in active.values())
    put('blocked_in_landing', 'reconstructed', {
        'shard_active_s': round(total_active, 1), 'landing_s_lower': round(sum(lo), 1), 'landing_s_upper': round(sum(up), 1),
        'share_lower': round(sum(lo) / total_active, 4), 'share_upper': round(sum(up) / total_active, 4)},
        'active time = first check_start or checked to last event, per shard; landing blocks the shard checker')

    wait_ok, wait_left, wait_left_to_end = [], [], []
    for g in groups:
        for m in g['members']:
            if g['result'] and g['result']['merged']:
                wait_ok.append(g['result']['t'] - m['t'])
            else:
                if g['result']:
                    wait_left.append(g['result']['t'] - m['t'])
                wait_left_to_end.append(last_event[g['shard']] - m['t'])
    put('batch_wait_s.landed', 'reconstructed', dist(wait_ok, (50, 95, 99)), 'checked to the group result that merged it')
    put('batch_wait_s.given_up', 'reconstructed', dist(wait_left, (50, 95, 99)), 'checked to merged=0')
    put('batch_wait_s.abandoned_restricted', 'reconstructed', dist(wait_left_to_end, (50, 95, 99)),
        'not landed (merged=0 or unfinished): checked to the shard\'s last event; censored, a lower bound')
    put('group_size', 'observed', {'landed': dict(sorted(collections.Counter(g['result']['size'] for g in landed).items())),
        'given_up': dict(sorted(collections.Counter(g['result']['size'] for g in given).items())),
        'landed_dist': dist([g['result']['size'] for g in landed])})
    put('gap_wait_s', 'observed', dist([e['seconds'] for e in of('gap')]), 'printed sleep of the group push gap')
    spans = []
    for j in jobs:
        start = None
        for e in j['events']:
            if e['type'] == 'yield' and e['kind'] == 'waits':
                start = e['t'] if start is None else start
            elif start is not None and e['type'] in LANDING + ('group_result',) and e['type'] != 'main_moved':
                spans.append(e['t'] - start); start = None
    put('yield', 'observed', {'messages': dict(collections.Counter(e['kind'] for e in of('yield'))),
        'site_messages': len(of('site_yield')), 'episode_s': dist(spans)},
        'the script prints a wait only for waits 1, 7, 13..., so messages undercount waits; episode = first message to next non-main_moved landing event')
    put('rest_read_s', 'observed', dict(dist([e['seconds'] for e in of('rest_read')], (95,)), failed=len(of('rest_read_failed'))),
        'whether a read served a group or a site landing is not printed')
    put('main_moved', 'observed', {'group_untouched': sum(not e['touching'] for e in of('main_moved')),
        'group_touched_replanned': sum(e['touching'] for e in of('main_moved')), 'site': len(of('site_main_moved'))})

    marks = refused + [dict(g['result'], shard=g['shard']) for g in landed]
    near = collections.Counter(e['class'] for e in refused
                               if any(f['shard'] != e['shard'] and abs(e['t'] - f['t']) <= NEAR_S for f in marks))
    put('refusals_within_20s_of_other_shard', 'observed', {'total': sum(near.values()), 'by_class': dict(sorted(near.items()))})

    winners, matched, nopush, noest = collections.Counter(), 0, 0, 0
    for e in refused:
        if e['class'] not in RACE:
            continue
        d, start = attempt_estimate(shard_events[e['shard']], e, True)
        if d is None:
            noest += 1; continue
        hit = pushes[bisect.bisect_left(ptimes, start - 1):bisect.bisect_right(ptimes, e['t'] + 1)]
        if hit:
            matched += 1; winners[push_class(hit[0])] += 1
        else:
            nopush += 1
    put('race_refusals_vs_main_pushes', 'reconstructed', {'race_refusals': matched + nopush + noest, 'with_a_push_in_window': matched,
        'no_push_in_window': nopush, 'no_window': noest, 'winner_first_push_in_window': dict(winners.most_common())},
        'window = tighter attempt estimate, 1 s slack; activity times have 1 s resolution; unknown = push outside the commit list')

    start = min(a for a, _ in active.values())
    end = max(e['t'] for e in every if e['type'] in LANDING + ('group_result', 'checked', 'check_start'))
    win = pushes[bisect.bisect_left(ptimes, start):bisect.bisect_right(ptimes, end)]
    own_t = {p['t'] for _, p in own}
    def gaps(ps):
        d = dist([b['t'] - a['t'] for a, b in zip(ps, ps[1:])])
        d.update({'p10': round(quantile([b['t'] - a['t'] for a, b in zip(ps, ps[1:])], .1), 2)} if len(ps) > 1 else {})
        return d
    put('window', 'observed', {'start': start, 'end': end, 'seconds': round(end - start, 1)}, 'first check_start/checked to last check or group-landing event')
    put('main_pushes.all', 'observed', {'n': len(win), 'per_hour': round(len(win) * 3600 / (end - start), 2), 'interval_s': gaps(win)})
    put('main_pushes.by_kind', 'observed', {k: {'n': sum(p['kind'] == k for p in win), 'interval_s': gaps([p for p in win if p['kind'] == k])}
                                            for k in ('push', 'pr_merge')})
    put('main_pushes.by_class', 'reconstructed', {k: {'n': n, 'interval_s': gaps([p for p in win if push_class(p) == k])}
                                                  for k, n in sorted(collections.Counter(map(push_class, win)).items())})
    mine = sum(p['t'] in own_t for p in win)
    put('main_pushes.own_and_external', 'reconstructed', {'own_group_landings_matched': mine,
        'own_proven_by_commit_count': len(proven), 'own_matched_by_time_only': len(own) - len(proven),
        'landed_groups_unmatched': len(landed) - len(own), 'matches_with_several_candidates': ambiguous,
        'external_pushes': len(win) - mine, 'external_per_hour': round((len(win) - mine) * 3600 / (end - start), 2),
        'external_mean_interval_s': round((end - start) / (len(win) - mine), 2)},
        'own = closest unused push within [-30 s, +2 s] of a merged=1 result, class batch or not in the commit list; site-claim pushes of these shards count as external')
    hours = collections.Counter(datetime.fromtimestamp(p['t'], timezone.utc).strftime('%d %H') for p in win)
    put('main_pushes.hourly_utc', 'observed', dict(sorted(hours.items())), 'day and hour; first and last hours are partial')
    disp = {}
    for width in (60, 300, 600):
        n = int((end - start) // width)
        c = [bisect.bisect_left(ptimes, start + (i + 1) * width) - bisect.bisect_left(ptimes, start + i * width) for i in range(n)]
        disp[str(width)] = {'bins': n, 'mean': round(statistics.fmean(c), 3), 'variance_over_mean': round(statistics.pvariance(c) / statistics.fmean(c), 3)}
    put('main_pushes.dispersion', 'reconstructed', disp, 'Poisson gives 1')

    machines, lanes_only = [], []
    for i in range(int((end - start) // 60) + 1):
        t = start + 60 * i
        l = sum(x['started'] <= t and (x['completed'] is None or t < x['completed']) for x in run['site_lanes'])
        lanes_only.append(l); machines.append(l + sum(j['started'] <= t < j['completed'] for j in jobs))
    three = lambda v: {'min': min(v), 'median': statistics.median(v), 'max': max(v)}
    put('landing_machines', 'reconstructed', {'shards_plus_site_lanes': three(machines), 'site_lanes': three(lanes_only)},
        'running jobs sampled each 60 s of the window; only site-lane runs in the capture are counted (the newest captured lane started %s UTC): a lower bound after that'
        % datetime.fromtimestamp(max(x['started'] for x in run['site_lanes']), timezone.utc).strftime('%d %H:%M'))
    jstart, jend = min(j['started'] for j in jobs), max(j['completed'] for j in jobs)
    first_land = min(g['events'][0]['t'] if g['events'] else g['result']['t'] for g in done)
    last_land = max(g['result']['t'] for g in done)
    members = sum(g['result']['landed'] for g in landed)
    put('landings_per_hour', 'reconstructed', {k: {'hours': round(s / 3600, 3), 'groups': round(len(landed) * 3600 / s, 3),
        'members': round(members * 3600 / s, 3)} for k, s in
        (('job_window', jend - jstart), ('active_landing_window', last_land - first_land), ('per_shard_activity_hour', total_active))})
    return obs

def reconcile(old_path, run):
    old = json.loads(Path(old_path).read_text())
    new = {j['shard']: j['events'] for j in run['jobs']}
    o = [dict(e, shard=j['shard']) for j in old['jobs'] for e in j['events']]
    ref = [e for e in o if e['type'] == 'refused']
    ok = [e for e in o if e['type'] == 'group_result' and e['merged']]
    near = sum(any(f['shard'] != e['shard'] and abs(e['t'] - f['t']) <= NEAR_S for f in ref + ok) for e in ref if e['reason'] == 'main')
    checked = [e['pr'] for e in o if e['type'] == 'checked']
    nref = [dict(e, shard=s) for s, v in new.items() for e in v if e['type'] == 'refused']
    nok = [dict(e, shard=s) for s, v in new.items() for e in v if e['type'] == 'group_result' and e['merged']]
    nnear = sum(any(f['shard'] != e['shard'] and abs(e['t'] - f['t']) <= NEAR_S for f in nref + nok) for e in nref if e['class'] in RACE)
    nchecked = [e['pr'] for v in new.values() for e in v if e['type'] == 'checked']
    pairs = collections.Counter()
    for e in o:
        hit = sorted({n['type'] for n in new.get(e['shard'], [])
                      if abs(n['t'] - e['t']) <= .005 and n['type'] in (e['type'], 'site_' + e['type'])})
        pairs['%s -> %s' % (e['type'], '|'.join(hit) or 'none')] += 1
    row = lambda a, b: {'older': a, 'new': b}
    return {'basis': 'observed', 'jobs': row(len(old['jobs']), len(run['jobs'])),
            'attempts': row(len(ref) + len(ok), len(nref) + len(nok)), 'landed': row(len(ok), len(nok)),
            'refused': row(len(ref), len(nref)), 'main': row(sum(e['reason'] == 'main' for e in ref), sum(e['class'] in RACE for e in nref)),
            'near20_main': row(near, nnear), 'checked': row(len(checked), len(nchecked)), 'unique_checked': row(len(set(checked)), len(set(nchecked))),
            'older_event_to_new_event': dict(sorted(pairs.items())),
            'note': 'older main_moved and yield counts also held site-claim landing lines, now typed site_*'}

def build(directory, old_trace=None):
    d = Path(directory)
    pushes = json.loads((d / 'main-pushes.json').read_text())['pushes']
    runs = {}
    for f in d.glob('landing-*.json'):
        r = json.loads(f.read_text())
        runs[r['role']] = r
    out = {'schema': 1, 'assumed': {'max_attempt_s': MAX_ATTEMPT_S, 'near_s': NEAR_S, 'push_timeout_s': 150},
           'runs': {role: {'run': runs[role]['run'], 'observations': analyse(runs[role], pushes)} for role in ('reference', 'holdout')}}
    if old_trace and Path(old_trace).exists():
        out['reconciliation_reference'] = reconcile(old_trace, runs['reference'])
    return out

def dumps(out):
    line = lambda v: json.dumps(v, separators=(',', ':'))
    blocks = []
    for role, r in out['runs'].items():
        body = ',\n'.join('%s:%s' % (line(k), line(v)) for k, v in r['observations'].items())
        blocks.append('%s:{"run":%d,"observations":{\n%s\n}}' % (line(role), r['run'], body))
    tail = ''.join(',\n"%s":%s' % (k, line(v)) for k, v in out.items() if k not in ('schema', 'runs'))
    return '{"schema":%d,\n"runs":{\n%s\n}%s}\n' % (out['schema'], ',\n'.join(blocks), tail)

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--dir', default='benchmarks/publisher/calibration')
    p.add_argument('--old-trace', default='benchmarks/publisher/trace-53157679363.json')
    a = p.parse_args(argv)
    (Path(a.dir) / 'observations.json').write_text(dumps(build(a.dir, a.old_trace)))

if __name__ == '__main__':
    main()
