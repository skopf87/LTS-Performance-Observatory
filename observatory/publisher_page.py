"""Phase 15 tables and figures, all generated from the stored results.

Writes dashboard/publisher.html (dark), docs/img/phase15-*.svg (light) and the marked tables
in docs/SINGLE-PUBLISHER-REPORT.md. `--check` fails when any of them is out of date.
"""

import argparse
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "benchmarks/publisher/results"
REPORT = ROOT / "docs/SINGLE-PUBLISHER-REPORT.md"
REPO = "https://github.com/skopf87/LTS-Performance-Observatory/blob/main/"
NAMES = {
    "distributed": "Distributed, as today",
    "distributed_keep": "Distributed, checks kept after a failed landing",
    "distributed_split": "Distributed, checks kept, only touched batches planned again",
    "single_serial": "Single, serial planning, groups up to 12",
    "single_cap12": "Single, 4 planners, groups up to 12",
    "single": "Single, 4 planners, groups up to 32",
    "single_all": "Single, 4 planners, up to 32, also lands site claims",
    "single_split": "Single, up to 32, only touched batches planned again",
}
SHORT = {"distributed": "Distributed", "single": "Single publisher", "single_all": "Single, also site claims", "single_cap12": "Single, groups up to 12"}
THEMES = {
    "dark": dict(surface="#15202b", ink="#eaf1f8", soft="#a9bacb", grid="#2b3a49", distributed="#338ced", single="#e76624", single_all="#00a888"),
    "light": dict(surface="#ffffff", ink="#191919", soft="#666666", grid="#e4e4e4", distributed="#257de0", single="#f47230", single_all="#00b894"),
}
SHOWN = ("distributed", "single", "single_all")


def load():
    names = ("backtest", "cases", "git")
    return {n: json.loads((RESULTS / f"{n}.json").read_text()) for n in names}


def esc(x):
    return html.escape(str(x), quote=True)


def num(x, digits=1):
    return "–" if x is None else f"{x:,.{digits}f}"


def signed(x, digits=1):
    return f"{x:+,.{digits}f}".replace("-", "−")


def ci(d, digits=1):
    return f"{signed(d['mean'], digits)} [{signed(d['ci95'][0], digits)}, {signed(d['ci95'][1], digits)}]"


# ---- figures ----------------------------------------------------------------------------

def text(x, y, s, t, anchor="start", size=12, ink="soft", weight=400):
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{size}" font-weight="{weight}" fill="{t[ink]}">{esc(s)}</text>'


def frame(w, h, t, body, label):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}" font-family="system-ui,sans-serif"><rect width="{w}" height="{h}" fill="{t["surface"]}"/>{"".join(body)}</svg>'


def legend(t, names, x=52, y=16, step=None):
    out = []
    for n in names:
        out.append(f'<line x1="{x}" x2="{x + 16}" y1="{y - 4}" y2="{y - 4}" stroke="{t[n]}" stroke-width="3" stroke-linecap="round"/>')
        out.append(text(x + 22, y, SHORT[n], t))
        x += step or 40 + 7 * len(SHORT[n])
    return out


def lines(theme, xs, series, ticks, unit, xlabel, label, reference=None):
    """series: {arm: [(value, low, high) per x]}; evenly spaced x positions, one y axis."""
    t, w, h, left, right, top, base = THEMES[theme], 720, 320, 52, 700, 34, 268
    px = lambda i: left + 24 + i * (right - left - 48) / (len(xs) - 1)
    py = lambda v: base - (base - top) * v / ticks[-1]
    out = legend(t, series)
    for v in ticks:
        out.append(f'<line x1="{left}" x2="{right}" y1="{py(v):.1f}" y2="{py(v):.1f}" stroke="{t["grid"]}"/>')
        out.append(text(left - 8, py(v) + 4, f"{v:,}", t, "end"))
    for i, x in enumerate(xs):
        out.append(text(px(i), base + 18, x, t, "middle"))
    out.append(text((left + right) / 2, h - 10, xlabel, t, "middle"))
    if reference:
        name, values = reference
        pts = [(px(i), py(v)) for i, v in enumerate(values) if v <= ticks[-1]]
        out.append(f'<polyline fill="none" stroke="{t["soft"]}" stroke-width="1.5" stroke-dasharray="6 4" points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in pts)}"/>')
        out.append(text(pts[-1][0] - 8, pts[-1][1] + 2, name, t, "end"))
    for arm, values in series.items():
        out.append(f'<polyline fill="none" stroke="{t[arm]}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" points="{" ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(values))}"/>')
    for arm, values in series.items():
        for i, v in enumerate(values):
            out.append(f'<circle cx="{px(i):.1f}" cy="{py(v):.1f}" r="4.5" fill="{t[arm]}" stroke="{t["surface"]}" stroke-width="2"/>')
    for i, x in enumerate(xs):  # one hit area per x: every series at once
        tip = f"{x} {unit}\n" + "\n".join(f"{SHORT[a]}: {num(v[i])}" for a, v in series.items())
        out.append(f'<rect class="hit" x="{px(i) - 30:.1f}" y="{top}" width="60" height="{base - top}" fill="transparent" data-tip="{esc(tip)}"/>')
    return frame(w, h, t, out, label)


def forest(theme, rows, span, ticks, label, xlabel):
    """rows: [(text, mean, low, high)]; interval of the paired difference around zero."""
    t, w, left, right = THEMES[theme], 720, 292, 690
    h = 34 + 24 * len(rows) + 46
    px = lambda v: left + (right - left) * (v - span[0]) / (span[1] - span[0])
    base = 28 + 24 * len(rows)
    out = [text(px(0) - 8, 16, "Distributed better", t, "end"), text(px(0) + 8, 16, "Single publisher better", t)]
    for v in ticks:
        out.append(f'<line x1="{px(v):.1f}" x2="{px(v):.1f}" y1="24" y2="{base}" stroke="{t["soft"] if v == 0 else t["grid"]}"/>')
        out.append(text(px(v), base + 18, signed(v, 0) if v else "0", t, "middle"))
    for i, (name, m, lo, hi) in enumerate(rows):
        y = 40 + 24 * i
        arm = "single" if m > 0 else "distributed"
        clip = lambda v: max(span[0], min(span[1], v))
        out.append(text(left - 12, y + 4, name, t, "end", ink="ink"))
        out.append(f'<line x1="{px(clip(lo)):.1f}" x2="{px(clip(hi)):.1f}" y1="{y}" y2="{y}" stroke="{t[arm]}" stroke-width="2" stroke-linecap="round"/>')
        out.append(f'<circle cx="{px(clip(m)):.1f}" cy="{y}" r="4.5" fill="{t[arm]}" stroke="{t["surface"]}" stroke-width="2"/>')
        out.append(f'<rect class="hit" x="0" y="{y - 12}" width="{w}" height="24" fill="transparent" data-tip="{esc(f"{name}: {signed(m)} batches [{signed(lo)}, {signed(hi)}]")}"/>')
    out.append(text((left + right) / 2, h - 8, xlabel, t, "middle"))
    return frame(w, h, t, out, label)


def bars(theme, rows, label):
    """rows: [(name, arm colour, value)], value at the tip."""
    t, w, left = THEMES[theme], 720, 292
    h, top = 16 + 32 * len(rows), max(v for *_, v in rows)
    out = []
    for i, (name, arm, v) in enumerate(rows):
        y, wide = 10 + 32 * i, 340 * v / top
        out.append(text(left - 12, y + 14, name, t, "end", ink="ink"))
        out.append(f'<path d="M{left},{y} h{max(0, wide - 4):.1f} q4,0 4,4 v12 q0,4 -4,4 h-{max(0, wide - 4):.1f} z" fill="{t[arm]}"/>')
        out.append(text(left + wide + 8, y + 14, num(v), t, ink="ink", weight=600))
        out.append(f'<rect class="hit" x="0" y="{y - 6}" width="{w}" height="32" fill="transparent" data-tip="{esc(f"{name}: {num(v)}")}"/>')
    return frame(w, h, t, out, label)


SENSITIVITY = [
    ("reference_rate", "Reference: 22 batches/h, 14 machines"),
    ("rate_44", "44 batches/h"),
    ("rate_88", "88 batches/h"),
    ("rate_176", "176 batches/h"),
    ("group_max_8", "Groups of 8 at most"),
    ("group_max_16", "Groups of 16 at most"),
    ("plan_time_x0.5", "Planning takes half the time"),
    ("plan_time_x2", "Planning takes twice the time"),
    ("plan_per_member_15", "Planning +15 s per batch"),
    ("plan_per_member_60", "Planning +60 s per batch"),
    ("plan_holdout", "Planning times of the second run"),
    ("no_touch", "No push touches another plan"),
    ("outside_45", "Other pushes every 45 s"),
    ("outside_180", "Other pushes every 180 s"),
    ("fetch_refusal_30", "30 % of reads refused"),
    ("push_refusal_30", "30 % of pushes refused"),
    ("outage_300", "Publisher (or shard 0) down 300 s"),
    ("stuck_reads", "Reads may hang (REST reads off)"),
    ("no_hangs", "No hanging pushes"),
]


def rate_ticks(top):
    step = next(s for s in (10, 20, 25, 50, 100, 200) if top / s <= 6)
    return list(range(0, int(top + step), step))


def figures(theme, d):
    c = d["cases"]
    rates = [r for r in (22, 44, 66, 88, 132, 176, 352)]
    late = {a: [c[f"long_{r}"][a]["late_batches_hour"] for r in rates] for a in SHOWN}
    top = max(max(v) for v in late.values())
    machines = [4, 10, 13, 14, 20]
    busy = {a: [c[f"machines_{n}"][a]["batches_hour"] for n in machines] for a in SHOWN}
    diff = lambda case, arm="single": c[case][arm]["vs_distributed"]["published"]
    rows = [(name, diff(k)["mean"], *diff(k)["ci95"]) for k, name in SENSITIVITY]
    return {
        "saturation": lines(theme, rates, late, rate_ticks(top), "batches/h checked", "Checked batches per hour, 14 machines", "Batches landed per hour against batches checked per hour", ("everything lands", rates)),
        "machines": lines(theme, machines, busy, rate_ticks(max(max(v) for v in busy.values())), "machines", "Machines in all, the publisher included", "Batches landed per hour against number of machines"),
        "sensitivity": forest(theme, rows, (-150, 100), (-150, -100, -50, 0, 50, 100), "Paired difference in landed batches, single publisher minus distributed", "Landed batches in 4 simulated hours, single publisher (up to 32) minus distributed"),
        "reads": bars(theme, [(SHORT[a], a if a in THEMES[theme] else "single", c["reference_rate"][a]["reads_per_batch_pooled"]) for a in ("distributed", "single_cap12", "single", "single_all")], "Git reads of main per landed batch"),
    }


# ---- tables -----------------------------------------------------------------------------

OBSERVED = {
    "replay_53157679363": ("Reference run 53157679363", dict(groups=18, pushes=163, races=89, hangs=53, published=68)),
    "replay_53168461729": ("Holdout run 53168461729", dict(groups=21, pushes=100, races=56, hangs=20, published=90)),
}
GIT_CASES = dict(reference="22 batches/h", rate_88="88 batches/h", refusals="10 % reads and pushes refused", outage="1,800 s outage, 10 % lost answers", blackout="300 s everything refused")


def tables(d):
    c, g, out = d["cases"], d["git"], {}
    rows = []
    for key, (name, seen) in OBSERVED.items():
        e = d["backtest"][key]["distributed"]
        made = dict(groups=e["groups"], pushes=e["pushes"], races=e["races_internal"] + e["races_external"], hangs=e["hangs"], published=e["published"])
        for k, what in (("groups", "Groups landed"), ("published", "Batches landed"), ("pushes", "Push attempts"), ("races", "Lost races"), ("hangs", "Pushes without an answer")):
            extra = {"groups": "groups_p5_p95", "published": "published_p5_p95"}.get(k)
            rows.append([name, what, seen[k], num(made[k]), f"{e[extra][0]}–{e[extra][1]}" if extra else ""])
    out["backtest"] = (["Run", "Distributed arm", "Observed", "Model mean", "Model 5–95 %"], rows)

    def arms(case, names):
        rows = []
        for a in names:
            e = c[case][a]
            v, k = (e.get(n, {}).get("published") for n in ("vs_distributed", "vs_keep"))
            rows.append([NAMES[a], num(e["published"]), ci(v) if v else "", ci(k) if k else "", num(e["groups_hour"]), num(e["reads_per_batch_pooled"]), num(e["reads"], 0), num(e["pushes"], 0), num(e["lost_checks"]), num(e["wait_p50"] / 60, 0) + " / " + num(e["wait_p95"] / 60, 0), num(e["restricted_wait"] / 60, 0), num(e["lane_wait_p50"] / 60, 0)])
        return rows

    head = ["Architecture", "Batches landed", "Against today [95 %]", "Against checks kept [95 %]", "Group landings/h", "Reads per batch", "Reads", "Pushes", "Checks lost", "Wait P50 / P95, min", "Mean wait incl. open, min", "Site lane wait P50, min"]
    every = ("distributed", "distributed_keep", "single_serial", "single_cap12", "single", "single_all")
    out["reference"] = (head, arms("reference_rate", every + ("distributed_split", "single_split")))
    out["long"] = (head, arms("long_22", every))
    out["long44"] = (head, arms("long_44", every))
    out["busy"] = (head, arms("busy_checkers", every))
    rows = []
    for r in (22, 44, 66, 88, 132, 176, 352):
        for a in ("distributed", "single_cap12", "single", "single_all"):
            e = c[f"long_{r}"][a]
            big = c[f"long_{r}_max64"].get(a)
            rows.append([r, NAMES[a], num(e["late_batches_hour"]), num(big["late_batches_hour"]) if big and a != "single_cap12" else "", signed(e["queue_growth_hour"]), num(100 * e["landing_busy"], 0) + " %", num(e["reads_per_batch_pooled"])])
    out["saturation"] = (["Checked/h", "Architecture", "Landed/h, hours 6–12", "Same, groups up to 64", "Backlog growth per hour", "Landing machine busy", "Reads per batch"], rows)
    rows = []
    for s in (0, 5, 10, 15, 20, 30, 45, 60):
        e = c[f"long_22_member_{s}" if s else "long_22"]
        rows.append([s, num(e["distributed"]["published"])] + [ci(e[a]["vs_distributed"]["published"]) for a in ("single_cap12", "single", "single_all")] + [ci(e["single"]["vs_keep"]["published"])])
    out["member"] = (["Planning, s per batch in the group", "Distributed, batches in 12 h", "Single ≤ 12", "Single ≤ 32", "Single ≤ 32 with site claims", "Single ≤ 32 against checks kept"], rows)
    rows = []
    for s in (0, 300, 1800, 7200):
        for a in ("distributed", "distributed_keep", "single", "single_all"):
            e = c[f"long_outage_{s}" if s else "long_22"][a]
            rows.append([f"{s:,}", NAMES[a], num(e["published"]), num(e["wait_p50"] / 60, 0), num(e["wait_p95"] / 60, 0), num(e["restricted_wait"] / 60, 0), num(e["lost_checks"])])
    out["outage"] = (["Outage, s", "Architecture", "Batches landed in 12 h", "Wait P50, min", "Wait P95, min", "Mean wait incl. open, min", "Checks lost"], rows)
    rows = []
    for k, name in SENSITIVITY + [(f"machines_{n}", f"Checkers always have work, {n} machines") for n in (4, 10, 13, 14, 20)] + [(f"group_wait_{w}", f"Group waits {w} s") for w in (0, 30, 60, 120, 300, 900)] + [(f"blackout_{s}", f"Everything refused for {s} s") for s in (60, 180, 300)] + [(f"outage_{s}", f"Outage {s} s") for s in (60, 180)] + [(f"{x}_refusal_10", f"10 % of {y} refused") for x, y in (("fetch", "reads"), ("push", "pushes"))] + [(f"plan_per_member_{s}", f"Planning +{s} s per batch") for s in (5, 10, 20, 30, 45)] + [("plan_time_x0.1", "Planning takes a tenth of the time"), ("plan_time_x0.25", "Planning takes a quarter of the time"), ("short_push", "Pushes answered within 30 s"), ("group_max_1", "Groups of 1"), ("group_max_4", "Groups of 4 at most"), ("group_max_32", "Groups of 32 at most"), ("lanes_fixed", "Site lanes do not react to our pushes"), ("no_outside", "No other pushes at all"), ("handoff_30", "Handoff takes 30 s, checkers always have work")]:
        v = c[k]
        rows.append([name, num(v["distributed"]["published"])] + [ci(v[a]["vs_distributed"]["published"]) for a in ("single_cap12", "single", "single_all")] + [num(v["distributed"]["reads_per_batch_pooled"]) + " → " + num(v["single"]["reads_per_batch_pooled"])])
    out["screening"] = (["Scenario", "Distributed, batches", "Single ≤ 12", "Single ≤ 32", "Single ≤ 32 with site claims", "Reads per batch"], rows)
    rows = []
    for case, name in GIT_CASES.items():
        for a, e in g[case]["arms"].items():
            v = e["vs_distributed"].get("published")
            rows.append([name, NAMES[a], len(g[case]["seeds"]), num(e["git"]["published"]), ci(v) if v else "", ci(e["vs_keep"]["published"]) if e["vs_keep"] else "", num(e["reads_per_batch_pooled"]), num(e["git"]["races"]), num(e["model"]["published"]), ci(e["model_minus_git"]["published"]), sum(e["safety"].values())])
    out["git"] = (["Scenario", "Architecture", "Pairs", "Batches landed in 4 h", "Against today [95 %]", "Against checks kept [95 %]", "Reads per batch", "Lost races", "Model, same seeds", "Model minus Git [95 %]", "Safety violations"], rows)
    rows = []
    for a, e in g["reference"]["arms"].items():
        k = e["cost"]
        rows.append([NAMES[a], num(k["http"], 0), num(k["bytes_out"] / 1e6, 2), num(k["bytes_in"] / 1e6, 2), num(k["client_cpu_s"]), num(k["server_cpu_s"]), num(k["peak_rss_kb"] / 1024, 0), num(k["queue_bytes"] / 1024, 0), num(k["handoff_bytes"] / 1024, 0), num(k["handoff_ms_p50"], 0) + " / " + num(k["handoff_ms_p95"], 0)])
    out["cost"] = (["Architecture", "HTTP requests", "MB from server", "MB to server", "Client CPU s", "Server CPU s", "Peak RSS of one process, MB", "Queue file, KB", "Bundles, KB", "Handoff P50 / P95, ms"], rows)
    return out


def markdown(table):
    head, rows = table
    line = lambda r: "| " + " | ".join(str(x) for x in r) + " |"
    return "\n".join([line(head), "|" + "---|" * len(head), *map(line, rows)])


def as_html(table):
    head, rows = table
    return '<div class="scroll"><table><thead><tr>' + "".join(f"<th>{esc(x)}</th>" for x in head) + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{esc(x)}</td>" for x in r) + "</tr>" for r in rows) + "</tbody></table></div>"


# ---- outputs ----------------------------------------------------------------------------

STYLE = (
    ":root{color-scheme:dark;background:#0e151d;color:#eaf1f8}*{box-sizing:border-box}body{margin:0;font:15px/1.55 system-ui;background:#0e151d;color:#eaf1f8}"
    "main{max-width:1120px;margin:auto;padding:20px}a{color:#77b7ff}h1{font-size:clamp(23px,4vw,32px);margin:0 0 8px}h2{font-size:20px;margin:0 0 6px}p,small{color:#a9bacb}"
    "section{background:#15202b;border:1px solid #2b3a49;border-radius:12px;padding:16px;margin:16px 0}.kind{display:inline-block;font-size:13px;font-weight:600;color:#eaf1f8;border:1px solid #526478;border-radius:6px;padding:2px 8px;margin-bottom:8px}"
    "svg{display:block;width:100%;max-width:760px;height:auto;margin:10px 0}.scroll{overflow-x:auto}table{border-collapse:collapse;font-size:13px;width:100%}th,td{text-align:left;padding:7px 9px;border-bottom:1px solid #2b3a49;vertical-align:top;font-variant-numeric:tabular-nums}th{color:#a9bacb}"
    "summary{cursor:pointer;color:#77b7ff;padding:6px 0}#tip{position:fixed;display:none;pointer-events:none;white-space:pre-line;background:#0e151d;border:1px solid #526478;border-radius:6px;padding:6px 9px;font-size:13px;z-index:2000}@media(max-width:480px){main{padding:12px}section{padding:12px}}"
)
SCRIPT = (
    "const tip=document.getElementById('tip');document.addEventListener('pointermove',e=>{const h=e.target.closest&&e.target.closest('.hit');"
    "if(!h){tip.style.display='none';return}tip.textContent=h.dataset.tip;tip.style.display='block';"
    "tip.style.left=Math.min(e.clientX+14,innerWidth-tip.offsetWidth-8)+'px';tip.style.top=Math.min(e.clientY+14,innerHeight-tip.offsetHeight-8)+'px'})"
)


def page(d):
    f, t = figures("dark", d), tables(d)
    fold = lambda name, title: f"<details><summary>{esc(title)}</summary>{as_html(t[name])}</details>"
    lead = json.loads((RESULTS / "summary.json").read_text())["dashboard"]
    parts = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="color-scheme" content="dark"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Single publisher benchmark</title><style>', STYLE, "</style></head><body><main>",
        "<h1>Single publisher or distributed landing?</h1>", *(f"<p>{esc(x)}</p>" for x in lead),
        f'<p><a href="{REPO}docs/SINGLE-PUBLISHER-REPORT.md">Full report</a> · <a href="{REPO}benchmarks/publisher/README.md">Raw data and reproduction</a></p>',
        '<section id="observed"><span class="kind">Historical observation</span><h2>What two real runs did, and how close the model comes</h2><p>Observed numbers come from job logs. The model saw service times of the reference run only.</p>', as_html(t["backtest"]), "</section>",
        '<section id="model"><span class="kind">Simulation</span><h2>Landed batches by load</h2><p>Simulated 12-hour runs, second half, 200 paired seeds. Simulated hours, not production.</p>', f["saturation"], fold("saturation", "Table: saturation"),
        "<h2>Upper bound: checkers always have work</h2><p>A distributed machine stops checking while it lands. Supply was about 22 batches per hour in the real run, so this is a bound, not a forecast. Simulated 4-hour runs, same number of machines in both architectures.</p>", f["machines"], fold("busy", "Table: 14 machines that always have work"),
        "<h2>What the answer depends on</h2><p>Difference in landed batches over 4 simulated hours, mean and 95 % interval over 200 paired seeds.</p>", f["sensitivity"], fold("screening", "Table: every screened scenario"),
        "<h2>Git reads per landed batch</h2><p>22 batches per hour, 14 machines.</p>", f["reads"], fold("reference", "Table: reference load"), fold("member", "Table: if planning takes longer for larger groups"), fold("outage", "Table: outages"), "</section>",
        '<section id="git"><span class="kind">Local Git measurement</span><h2>Real Git processes against a local server</h2><p>Every machine is a process with its own clone. Waiting is compressed 60 times, so only counts are results, not speed. No traffic left the test machine.</p>', as_html(t["git"]), fold("cost", "Table: measured cost of one 4-hour run, reference load"), "</section>",
        '</main><div id="tip" role="status"></div><script>', SCRIPT, "</script></body></html>",
    ]
    return "".join(parts)


def report(d, source):
    for name, table in tables(d).items():
        block = f"<!-- table:{name} -->\n{markdown(table)}\n<!-- end:{name} -->"
        source = re.sub(f"<!-- table:{name} -->.*?<!-- end:{name} -->", lambda _: block, source, flags=re.S)
    return source


def outputs():
    d = load()
    out = {ROOT / f"docs/img/phase15-{n}.svg": s + "\n" for n, s in figures("light", d).items()}
    out[ROOT / "dashboard/publisher.html"] = page(d) + "\n"
    out[REPORT] = report(d, REPORT.read_text())
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    check, old = p.parse_args().check, []
    for path, body in outputs().items():
        if check:
            old += [str(path)] if not path.is_file() or path.read_text() != body else []
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body)
    if old:
        raise SystemExit("out of date: " + ", ".join(old))


if __name__ == "__main__":
    main()
