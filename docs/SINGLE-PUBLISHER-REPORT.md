# Single publisher or distributed landing: an independent benchmark

For the maintainers of [Left to Solve / open-math-agents](https://github.com/lefttosolve2/open-math-agents). Version of 2 January 2027. Independent community work. Nothing was changed or tested in production.

Three kinds of evidence appear here and are kept apart: **historical observation** (job logs and push times of two public runs), **simulation** (simulated hours of a calibrated model) and **local Git measurement** (real Git processes against a server on 127.0.0.1).

## Executive summary

**A single publisher would mainly save GitHub traffic.** In the model, one publisher for checked batches and site claims cuts the reads of main per landed batch to between a fifth and an eighth of today's. It does not raise throughput at today's load.

**Most of the shorter wait does not need a single publisher.** It comes from landing the site lanes' claims together with the checked batches. Shards could do that too if they were handed claims that are already checked, which needs new code. It would save a quarter to 40 % of the reads. A single publisher then cuts the rest by three to five.

| Simulation: 12 hours, 22 checked batches per hour, 14 machines | Distributed, as today | Shards also land site claims | Proposed single publisher |
|---|---|---|---|
| Git reads of main, site lanes included | 4,942 | 2,818 | 580 |
| Pushes, site lanes included | 1,866 | 1,014 | 180 |
| Mean wait from checked to landed, open batches included | 66 min | 53 min | 48 min |
| Median wait of a site claim | 28 min | 47 min | 29 min |
| Batches landed per hour, hours 6 to 12 | 21.8 | 21.9 | 21.8 |
| Group landings per hour | 11.6 | 15.5 | 5.1 |

"Proposed" is one publisher that also lands the site claims, builds groups of up to 32, and lets a batch leave its group when main touches what its plan read.

- **A publisher that only replaces the shards gains little or loses.** With groups of up to 12 it lands about 20 per hour when 22 arrive, and batches wait 84 instead of 66 minutes. With 32, and if a touched batch may leave its group, it matches today at 22 per hour with 60 % fewer reads, but falls behind at 66.
- **The publisher reaches its limit much earlier than distributed landing.** The proposed variant keeps up with 44 batches per hour and almost with 66, falls behind at 88 and collapses at 132. At 88 today's landing falls behind by about 6 batches per hour, the proposal by 14, and shards that also land site claims by 1.

**What could overturn this**

- **The wait gain is uncertain.** When the two real runs are replayed, the proposal's mean wait is only 4 and 5 minutes shorter, and for the first run the interval almost reaches zero. Shards that also land site claims save 9 minutes in the first run and 2 in the second. The saving of reads holds in both (12.1 to 1.6 and 9.1 to 2.0 per landed batch).
- **It depends on how the site lanes behave.** If they pushed at fixed times instead of waiting for the same gaps, the proposal would land slightly fewer batches than today over 4 hours (−2.8 of 66) and as many over 12. Their number (seven) and their share of the pushes are reconstructed, not logged.
- **It depends on large groups.** The largest group in the logs has 9 batches. With at most 12 the proposal lands no more than today, but still saves reads.

**Already available upstream:** the switch `.github/publisher-lanes` sends both the `[batch]` and the `[site]` landings to a central publisher, for the whole repository and until an expiry time. It was off in both runs. A pilot can start from it.

## Research question

Several machines check proofs in parallel. Today each also lands its own checked batches: it reads main, plans a group, waits for its turn, pushes, and tries again when somebody else was faster. Would it be better if the machines only checked and one machine landed everything? Under which conditions, and where does that stop being true?

The maintainer withdrew [PR #432784](https://github.com/lefttosolve2/open-math-agents/pull/432784) (landing slots) and named a single lander for all shards as the next attempt. Slots are not studied here.

## Setup

| Part | What it does |
|---|---|
| Landing rules | One implementation of upstream's rules at commit `63d60e44`, executed by both the model and the Git benchmark, for both architectures ([`landing_policy.py`](../observatory/landing_policy.py)) |
| Model | Event clock with other writers' pushes, pushes that hang, slow and refused reads, and seven site lanes that compete for the same gaps ([`landing_sim.py`](../observatory/landing_sim.py)) |
| Git benchmark | Every machine is a process with its own clone. Fetch, push, lost races, bundles, SQLite transactions and push timeouts are real. Waiting is compressed 60 times ([`publisher_bench.py`](../observatory/publisher_bench.py)) |
| Recovery tests | Checkers and a publisher around a durable queue, killed with SIGKILL in 300 random runs and 13 fixed scenarios ([details](SINGLE-PUBLISHER.md)) |

Both architectures get the same checked batches at the same times, the same outside pushes, hang periods, refusal rates, time budget and number of machines. The publisher's machine is taken from the checkers. The group wait counts from the check in every design. That slightly favours the distributed ones, because their batches keep arriving during a landing, while a real shard checks nothing then. Differences are paired by seed, with 95 % bootstrap intervals over 200 seeds. These intervals describe the spread of the model, **not** the error of its assumptions. They are not corrected for the large number of scenarios, so a single interval that just misses zero means little.

**Architectures compared**

- *Distributed, as today*: 14 shards, groups of up to 12, a group that fails loses its checks.
- *Distributed, checks kept*: the same, but the checks survive.
- *Distributed, shards also land site claims*: checks kept, and the site lanes hand their claims to the shards. This is the control for everything a publisher gains only because it takes over the site claims. It is not what upstream does today: shards 0 and 1 may take claims, but they claim, check and push them separately. Upstream reduced this in December, because whole claims had blocked shards for 80 to 231 minutes. The control assumes claims that are already checked.
- *Single, up to 12* and *up to 32*: checkers hand batches over durably. One publisher pushes, and plans up to four groups beside the landing. With *serial planning* it plans only when the previous landing is over.
- *Proposed*: up to 32, site claims included, a touched batch leaves the group.

**How the variants were chosen.** The choice of 32 batches, 300 s group wait and four planners was made on a grid over seeds 0 to 39 in an earlier version of the model. Group size mattered most, wait and planners little. In the final grid ([`tuning.csv`](../benchmarks/publisher/results/tuning.csv)) this is not the best cell: eight planners with a 60 s wait land slightly more at 22 batches per hour, and 900 s needs fewer reads at every load. We kept the setting instead of choosing again. The rule that a touched batch leaves was added after looking at exploratory runs that were not stored. All reported results use other seeds.

## Historical calibration

Model inputs come only from run [53157679363](https://github.com/lefttosolve2/open-math-agents/actions/runs/53157679363). Run [53168461729](https://github.com/lefttosolve2/open-math-agents/actions/runs/53168461729), which does not overlap with it, was chosen as the check before looking at it.

| Observed in the logs | Reference run | Second run |
|---|---|---|
| Shards, push attempts, landed groups | 14, 163, 18 | 14, 100, 21 |
| Refused pushes: lost race / no answer / HTTP 429 or other | 89 / 53 / 3 | 56 / 20 / 3 |
| Checked batches landed | 68 of 99 | 90 of 90 |
| Groups given up (batches in them) | 9 (32) | 0 |
| Largest group | 9 | 8 |
| Batches per landed group, median | 4 | 5 |
| Attempts per landed group, median | 4.5 | 3 |
| Shard time spent landing (lower and upper bound) | 32–50 % | 26–46 % |
| Wait from checked to landed, P50 / P95 / P99 | 29 / 95 / 122 min | 31 / 83 / 102 min |
| Mean time between changes of main, all writers | 80 s | 89 s |

**What the earlier simulation got wrong, and why the maintainer's numbers differ**

- **The 91 seconds are not the shards' gap.** They are the earliest moment at which the *merger* reads main again after its own push. Shards wait 100 s after the newest batch or site commit while the merger is active, otherwise 150 s. All waiting machines wake at the same second, which explains why refusals cluster.
- **6.9 and 5.8 group landings per hour are modelled values**, published by the maintainer for today's distributed landing with 13 shards at medium and heavy load. They were compared with 1.3 and 0.5 for the slot design, not with a single publisher.
- **The logs show 3.6 to 5.1 landings per hour in the reference run and 4.4 to 6.4 in the second**, depending on whether the whole job time or only the active landing window counts.
- **Our first simulation gave 9.1.** It had groups of 8 and a 300 s wait instead of 12 and 900 s, no planning time, no pushes that hang until the 150 s limit, and it applied the 91 s to everybody.
- **The calibrated model still lands too often.** Over the same 4.5 hours of the reference run it gives 5.8 per hour, observed were 4.0. In the second run it gives 7.3 against 5.3. That 5.8 equals one of the maintainer's figures is a coincidence. We did not fit the model to remove the error.
- **About 20 machines land, not 14:** seven site lanes wait for the same gaps. Shard 0 only sweeps credit by default and landed nothing in either run, which fits the maintainer's 13. The model lets all 14 land. The merger and API merges come on top.
- **Hanging matters, not only collisions.** 53 of 145 refused pushes got no answer for about 150 s. In six periods of 6 to 17 minutes no Git push by anyone reached main. About one read in ten hung for 17 to 25 minutes. The REST reads (`.github/lanes-main-rest`), on in the second run, cut such reads after 300 s. All scenarios below assume that they stay on.

**How good is the model?** Both runs were replayed with their own checked batches, outside pushes and hang periods. The second run is therefore a conditional check, not a forecast.

<!-- table:backtest -->
| Run |  | Observed | Model: distributed (5–95 %) | Model: shards land site claims | Model: proposed |
|---|---|---|---|---|---|
| Reference run 53157679363 | Groups landed | 18 | 26.1 (22–31) | 42.7 | 13.1 |
| Reference run 53157679363 | Batches landed | 68 | 80.6 (68–92) | 88.6 | 86.7 |
| Reference run 53157679363 | Push attempts | 163 | 162.6 | 210.9 | 39.6 |
| Reference run 53157679363 | Lost races | 89 | 74.8 | 88.7 | 14.5 |
| Reference run 53157679363 | Pushes without an answer | 53 | 60.5 | 77.8 | 11.7 |
| Reference run 53157679363 | Wait P50 of landed batches, min | 29 | 62.3 | 62.1 | 62.2 |
| Reference run 53157679363 | Wait P95 of landed batches, min | 95 | 151.3 | 148.7 | 154.3 |
| Second run 53168461729 | Groups landed | 21 | 29.3 (26–32) | 45.5 | 18.8 |
| Second run 53168461729 | Batches landed | 90 | 85.4 (77–90) | 86.2 | 85.3 |
| Second run 53168461729 | Push attempts | 100 | 148.1 | 200.8 | 51.0 |
| Second run 53168461729 | Lost races | 56 | 82.5 | 100.3 | 17.5 |
| Second run 53168461729 | Pushes without an answer | 20 | 34.5 | 52.7 | 14.0 |
| Second run 53168461729 | Wait P50 of landed batches, min | 31 | 44.5 | 44.1 | 37.0 |
| Second run 53168461729 | Wait P95 of landed batches, min | 83 | 98.5 | 94.0 | 98.7 |
<!-- end:backtest -->

- It lands 40 to 45 % too many groups, and in the second run it pushes half as often again as the real shards did.
- Landed batches wait longer in the model than in the logs, in the reference run about twice as long.
- So absolute rates and waits should not be read as forecasts. Whether the model flatters a single publisher to the same degree cannot be checked, because none has been observed.

What the alternatives would have done in these two runs:

<!-- table:replayed -->
| Run | Architecture | Batches against today [95 %] | Mean wait against today, min [95 %] | Reads per landed batch, site lanes included |
|---|---|---|---|---|
| Reference run 53157679363 | Distributed, checks kept, shards also land site claims | +8.1 [+6.8, +9.4] | −9.3 [−11.1, −7.7] | 12.1 → 8.0 |
| Reference run 53157679363 | Single, 4 planners, groups up to 12 | −23.1 [−26.2, −19.7] | +36.2 [+31.2, +41.2] | 12.1 → 8.6 |
| Reference run 53157679363 | Single, 4 planners, groups up to 32 | −10.4 [−14.7, −6.2] | +26.4 [+20.9, +32.0] | 12.1 → 7.3 |
| Reference run 53157679363 | Proposed: as above, a touched batch leaves the group | +6.1 [+4.0, +8.2] | −4.4 [−8.3, −0.2] | 12.1 → 1.6 |
| Second run 53168461729 | Distributed, checks kept, shards also land site claims | +0.8 [+0.1, +1.6] | −1.7 [−2.7, −0.8] | 9.1 → 6.8 |
| Second run 53168461729 | Single, 4 planners, groups up to 12 | −7.3 [−9.5, −5.3] | +13.8 [+11.1, +16.5] | 9.1 → 5.0 |
| Second run 53168461729 | Single, 4 planners, groups up to 32 | −0.7 [−2.5, +0.9] | +5.2 [+2.5, +8.0] | 9.1 → 4.9 |
| Second run 53168461729 | Proposed: as above, a touched batch leaves the group | −0.2 [−1.1, +0.9] | −5.4 [−7.0, −3.9] | 9.1 → 2.0 |
<!-- end:replayed -->

**Known and unknown.** Observed: everything in the first table. Reconstructed: reading, pushing and planning times, touched plans, hang periods, the site lanes' share (24 % of all outside changes). Assumed: 2 s for a look at main after a failed push, 2 s for the handoff. Unknown: planning time for groups above 9, the publisher's real network path, and landed proof files per hour (known for 23 and 35 batches only, so not reported).

## Results

### Today's load: 22 batches per hour, 14 machines

Simulation, 12 hours, 200 paired seeds.

<!-- table:long -->
| Architecture | Batches landed | Against today [95 %] | Against shards landing site claims [95 %] | Group landings/h | Reads per batch, without site lanes | All reads, site lanes included | All pushes, site lanes included | Checks lost | Wait P50 / P95, min | Mean wait incl. open, min | Site lane wait P50, min |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Distributed, as today | 236.4 |  |  | 11.6 | 12.6 | 4,942 | 1,866 | 25.0 | 57 / 159 | 66 | 28 |
| Distributed, checks kept after a failed landing | 238.7 | +2.3 [+1.5, +3.2] | −4.8 [−5.5, −4.0] | 11.5 | 12.2 | 4,868 | 1,837 | 0.0 | 56 / 139 | 63 | 27 |
| Distributed, checks kept, shards also land site claims | 243.5 | +7.1 [+6.3, +8.0] |  | 15.5 | 11.6 | 2,818 | 1,014 | 0.0 | 49 / 113 | 53 | 47 |
| Single, serial planning, groups up to 12 | 179.6 | −56.9 [−62.3, −51.7] | −64.0 [−69.4, −58.7] | 1.4 | 1.4 | 1,410 | 533 | 0.0 | 148 / 242 | 137 | 13 |
| Single, 4 planners, groups up to 12 | 220.8 | −15.7 [−19.1, −12.5] | −22.8 [−26.4, −19.7] | 2.3 | 1.8 | 1,610 | 594 | 0.0 | 78 / 183 | 84 | 14 |
| Single, 4 planners, groups up to 32 | 231.9 | −4.5 [−7.8, −1.5] | −11.7 [−14.8, −8.6] | 2.6 | 2.2 | 1,708 | 611 | 0.0 | 52 / 175 | 70 | 14 |
| Single, up to 32, also lands site claims | 246.2 | +9.8 [+8.2, +11.3] | +2.6 [+1.3, +4.0] | 3.8 | 2.0 | 504 | 137 | 0.0 | 40 / 107 | 46 | 39 |
| Proposed: as above, a touched batch leaves the group | 245.0 | +8.6 [+7.4, +9.8] | +1.5 [+0.5, +2.4] | 5.1 | 2.4 | 580 | 180 | 0.0 | 37 / 123 | 48 | 29 |
| Single, up to 32, only touched batches planned again | 236.9 | +0.5 [−0.9, +1.9] | −6.6 [−8.0, −5.3] | 4.0 | 2.6 | 1,883 | 705 | 0.0 | 50 / 172 | 66 | 15 |
<!-- end:long -->

![Git reads of main per landed batch](img/phase15-reads.svg)

- **Reads and pushes** fall with every single publisher, because one machine looks at main instead of fourteen. The full saving needs the site claims too. As long as the seven site lanes land for themselves, their own reads remain.
- **Waits** fall only when the site claims are landed too. Otherwise the publisher is one of eight that compete for the same gaps, against seven site lanes. In the model of today 14 of 21 competitors are shards.
- **Site claims** wait longer when shards collect them, because a shard waits up to 900 s for its group. The proposed publisher with groups of up to 32 does not have this cost, the other variants that take the claims do (37 to 57 minutes).
- **Keeping checks** after a failed landing avoids about 25 lost checks in 12 hours and changes little else.

The same with groups of at most 12, as today:

<details><summary>Table: groups of at most 12</summary>

<!-- table:max12 -->
| Architecture | Batches landed | Against today [95 %] | Against shards landing site claims [95 %] | Group landings/h | Reads per batch, without site lanes | All reads, site lanes included | All pushes, site lanes included | Checks lost | Wait P50 / P95, min | Mean wait incl. open, min | Site lane wait P50, min |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Distributed, as today | 236.4 |  |  | 11.6 | 12.6 | 4,942 | 1,866 | 25.0 | 57 / 159 | 66 | 28 |
| Distributed, checks kept, shards also land site claims | 243.5 | +7.1 [+6.3, +8.0] |  | 15.5 | 11.6 | 2,818 | 1,014 | 0.0 | 49 / 113 | 53 | 47 |
| Single, 4 planners, groups up to 12 | 222.3 | −14.1 [−17.3, −11.0] | −21.2 [−24.5, −18.0] | 2.6 | 2.2 | 1,712 | 613 | 0.0 | 74 / 189 | 82 | 14 |
| Single, up to 12, also lands site claims | 236.9 | +0.5 [−1.5, +2.6] | −6.6 [−8.6, −4.6] | 3.8 | 2.1 | 504 | 135 | 0.0 | 57 / 119 | 59 | 57 |
| Proposed: as above, a touched batch leaves the group | 237.9 | +1.5 [−0.8, +3.9] | −5.6 [−7.8, −3.3] | 5.4 | 2.6 | 608 | 189 | 0.0 | 45 / 148 | 59 | 37 |
<!-- end:max12 -->

</details>

The first four hours from an empty start, with the variants that plan only touched batches again:

<details><summary>Table: first 4 hours</summary>

<!-- table:reference -->
| Architecture | Batches landed | Against today [95 %] | Against shards landing site claims [95 %] | Group landings/h | Reads per batch, without site lanes | All reads, site lanes included | All pushes, site lanes included | Checks lost | Wait P50 / P95, min | Mean wait incl. open, min | Site lane wait P50, min |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Distributed, as today | 63.1 |  |  | 10.1 | 13.1 | 1,377 | 513 | 4.1 | 47 / 111 | 53 | 20 |
| Distributed, checks kept after a failed landing | 64.2 | +1.1 [+0.5, +1.7] | −4.0 [−4.8, −3.3] | 10.0 | 12.8 | 1,370 | 511 | 0.0 | 48 / 111 | 52 | 20 |
| Distributed, checks kept, shards also land site claims | 68.3 | +5.1 [+4.4, +6.0] |  | 13.7 | 12.1 | 828 | 293 | 0.0 | 44 / 100 | 47 | 43 |
| Single, serial planning, groups up to 12 | 51.0 | −12.2 [−14.5, −9.8] | −17.3 [−19.5, −14.8] | 1.3 | 1.5 | 457 | 172 | 0.0 | 72 / 109 | 64 | 13 |
| Single, 4 planners, groups up to 12 | 57.9 | −5.2 [−7.1, −3.3] | −10.3 [−12.4, −8.4] | 2.0 | 2.0 | 505 | 187 | 0.0 | 53 / 102 | 55 | 13 |
| Single, 4 planners, groups up to 32 | 62.6 | −0.5 [−2.7, +1.8] | −5.6 [−8.0, −3.4] | 2.7 | 2.6 | 559 | 200 | 0.0 | 43 / 97 | 52 | 14 |
| Single, up to 32, also lands site claims | 71.4 | +8.2 [+6.9, +9.7] | +3.1 [+1.8, +4.6] | 3.6 | 2.3 | 162 | 44 | 0.0 | 38 / 87 | 41 | 37 |
| Proposed: as above, a touched batch leaves the group | 70.3 | +7.1 [+6.1, +8.4] | +2.0 [+1.0, +3.0] | 4.8 | 2.7 | 187 | 58 | 0.0 | 33 / 101 | 42 | 28 |
| Distributed, checks kept, only touched batches planned again | 60.6 | −2.5 [−3.2, −1.7] | −7.6 [−8.5, −6.7] | 10.8 | 14.9 | 1,471 | 555 | 0.0 | 50 / 119 | 56 | 21 |
| Distributed, as above, only touched batches planned again | 64.8 | +1.7 [+0.9, +2.5] | −3.5 [−4.2, −2.7] | 14.5 | 14.1 | 914 | 332 | 0.0 | 46 / 111 | 51 | 44 |
| Single, up to 32, only touched batches planned again | 61.9 | −1.2 [−2.6, +0.2] | −6.4 [−7.8, −4.9] | 3.7 | 3.1 | 601 | 223 | 0.0 | 42 / 120 | 53 | 14 |
<!-- end:reference -->

</details>

### Where the single publisher becomes the bottleneck

![Landed against checked batches per hour](img/phase15-saturation.svg)

Simulation, 12 hours. Rates are from hours 6 to 12, so a steady state shows as backlog growth near zero.

<!-- table:saturation -->
| Checked/h | Architecture | Landed/h, hours 6–12 | Same, groups up to 64 | Backlog growth per hour | Landing machine busy | Reads per batch, without site lanes |
|---|---|---|---|---|---|---|
| 22 | Distributed, as today | 21.8 |  | +0.1 | 58 % | 12.6 |
| 22 | Distributed, checks kept, shards also land site claims | 21.9 |  | −0.1 | 62 % | 11.6 |
| 22 | Single, 4 planners, groups up to 12 | 20.2 |  | +1.6 | 84 % | 1.8 |
| 22 | Single, 4 planners, groups up to 32 | 21.2 | 21.2 | +0.6 | 91 % | 2.2 |
| 22 | Single, up to 32, also lands site claims | 21.7 | 21.6 | +0.2 | 88 % | 2.0 |
| 22 | Proposed: as above, a touched batch leaves the group | 21.8 | 21.8 | +0.1 | 85 % | 2.4 |
| 44 | Distributed, as today | 42.8 |  | +1.0 | 77 % | 8.9 |
| 44 | Distributed, checks kept, shards also land site claims | 43.8 |  | +0.0 | 75 % | 7.2 |
| 44 | Single, 4 planners, groups up to 12 | 25.0 |  | +18.9 | 92 % | 1.5 |
| 44 | Single, 4 planners, groups up to 32 | 33.6 | 35.0 | +10.2 | 94 % | 1.3 |
| 44 | Single, up to 32, also lands site claims | 42.6 | 42.3 | +1.3 | 92 % | 1.0 |
| 44 | Proposed: as above, a touched batch leaves the group | 43.5 | 43.2 | +0.4 | 88 % | 1.2 |
| 66 | Distributed, as today | 62.9 |  | +2.8 | 84 % | 6.4 |
| 66 | Distributed, checks kept, shards also land site claims | 65.7 |  | +0.1 | 81 % | 5.2 |
| 66 | Single, 4 planners, groups up to 12 | 26.5 |  | +39.3 | 94 % | 1.5 |
| 66 | Single, 4 planners, groups up to 32 | 35.9 | 42.1 | +29.8 | 96 % | 1.2 |
| 66 | Single, up to 32, also lands site claims | 53.8 | 61.1 | +11.9 | 95 % | 0.8 |
| 66 | Proposed: as above, a touched batch leaves the group | 63.5 | 64.7 | +2.3 | 90 % | 0.9 |
| 88 | Distributed, as today | 82.5 |  | +5.8 | 87 % | 5.0 |
| 88 | Distributed, checks kept, shards also land site claims | 87.3 |  | +0.9 | 85 % | 4.0 |
| 88 | Single, 4 planners, groups up to 12 | 26.4 |  | +61.8 | 95 % | 1.5 |
| 88 | Single, 4 planners, groups up to 32 | 36.5 | 43.8 | +51.8 | 96 % | 1.1 |
| 88 | Single, up to 32, also lands site claims | 57.8 | 68.8 | +30.5 | 96 % | 0.8 |
| 88 | Proposed: as above, a touched batch leaves the group | 74.4 | 86.8 | +13.9 | 94 % | 0.8 |
| 132 | Distributed, as today | 112.2 |  | +19.9 | 91 % | 3.5 |
| 132 | Distributed, checks kept, shards also land site claims | 126.6 |  | +5.5 | 89 % | 2.8 |
| 132 | Single, 4 planners, groups up to 12 | 26.1 |  | +106.0 | 96 % | 1.7 |
| 132 | Single, 4 planners, groups up to 32 | 37.4 | 45.0 | +94.7 | 96 % | 1.1 |
| 132 | Single, up to 32, also lands site claims | 56.9 | 80.4 | +75.2 | 96 % | 0.7 |
| 132 | Proposed: as above, a touched batch leaves the group | 40.0 | 126.8 | +92.1 | 96 % | 1.0 |
| 176 | Distributed, as today | 130.7 |  | +44.7 | 92 % | 2.9 |
| 176 | Distributed, checks kept, shards also land site claims | 157.3 |  | +18.1 | 91 % | 2.3 |
| 176 | Single, 4 planners, groups up to 12 | 26.7 |  | +148.8 | 96 % | 1.8 |
| 176 | Single, 4 planners, groups up to 32 | 36.5 | 46.0 | +138.9 | 96 % | 1.1 |
| 176 | Single, up to 32, also lands site claims | 56.2 | 81.4 | +119.3 | 96 % | 0.8 |
| 176 | Proposed: as above, a touched batch leaves the group | 25.6 | 138.5 | +149.9 | 96 % | 1.3 |
| 352 | Distributed, as today | 141.3 |  | +210.7 | 94 % | 2.5 |
| 352 | Distributed, checks kept, shards also land site claims | 188.5 |  | +163.6 | 94 % | 1.8 |
| 352 | Single, 4 planners, groups up to 12 | 26.7 |  | +325.4 | 97 % | 1.8 |
| 352 | Single, 4 planners, groups up to 32 | 39.4 | 46.1 | +312.6 | 96 % | 1.1 |
| 352 | Single, up to 32, also lands site claims | 60.8 | 79.8 | +291.3 | 96 % | 0.7 |
| 352 | Proposed: as above, a touched batch leaves the group | 43.6 | 45.0 | +308.4 | 97 % | 1.0 |
<!-- end:saturation -->

- **Single, groups of up to 12, batches only:** about 27 per hour at most, and already behind at 22.
- **Single, up to 32, batches only:** 36 to 39 per hour at most, and slightly behind at 22.
- **Proposed:** keeps up with 44 per hour and almost with 66, about as well as today. At 132 its rate falls to 40, below the variant without the rule that touched batches leave (57). Groups planned far ahead grow stale while they wait, and every batch that leaves has to be planned again. Limiting the number of waiting groups may avoid this. We did not test it.
- **Distributed:** still lands 112 per hour at 132, and 127 if the shards also land the site claims.
- **The group wait hardly matters** between 0 and 900 s. The group size does. Groups of up to 64 would carry the proposal through 132 per hour, but not through 352, and nothing near that size has been observed.

### If checkers always have work

![Landed batches by number of machines](img/phase15-machines.svg)

A shard that lands does not check. In the logs that is a quarter to a half of its time. If there were always more to check, the freed time would turn into more batches, and here the proposal leads clearly. This is an **upper bound**: the real run received about 22 batches per hour, and nothing in the data shows unlimited supply. With four machines the gain is small. With one machine there is nothing to separate.

<details><summary>Table: 14 machines that always have work</summary>

<!-- table:busy -->
| Architecture | Batches landed | Against today [95 %] | Against shards landing site claims [95 %] | Group landings/h | Reads per batch, without site lanes | All reads, site lanes included | All pushes, site lanes included | Checks lost | Wait P50 / P95, min | Mean wait incl. open, min | Site lane wait P50, min |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Distributed, as today | 96.9 |  |  | 7.6 | 5.8 | 1,058 | 390 | 6.4 | 47 / 121 | 54 | 18 |
| Distributed, checks kept after a failed landing | 99.5 | +2.6 [+1.8, +3.3] | −11.2 [−12.3, −10.0] | 7.7 | 5.7 | 1,059 | 390 | 0.0 | 47 / 120 | 53 | 17 |
| Distributed, checks kept, shards also land site claims | 110.7 | +13.8 [+12.5, +15.0] |  | 8.6 | 4.0 | 443 | 148 | 0.0 | 42 / 103 | 46 | 62 |
| Single, serial planning, groups up to 12 | 63.0 | −33.9 [−37.2, −30.5] | −47.6 [−51.1, −44.5] | 1.3 | 1.3 | 459 | 171 | 0.0 | 91 / 146 | 89 | 13 |
| Single, 4 planners, groups up to 12 | 90.9 | −6.0 [−9.8, −2.2] | −19.8 [−23.4, −16.2] | 2.0 | 1.5 | 520 | 185 | 0.0 | 71 / 131 | 75 | 13 |
| Single, 4 planners, groups up to 32 | 104.5 | +7.6 [+2.6, +12.7] | −6.2 [−11.0, −1.1] | 2.0 | 1.5 | 545 | 185 | 0.0 | 57 / 120 | 70 | 13 |
| Single, up to 32, also lands site claims | 140.4 | +43.5 [+39.5, +47.2] | +29.7 [+25.8, +33.5] | 3.1 | 1.2 | 162 | 37 | 0.0 | 46 / 104 | 51 | 44 |
| Proposed: as above, a touched batch leaves the group | 150.7 | +53.8 [+51.3, +56.3] | +40.0 [+37.8, +42.3] | 4.9 | 1.3 | 197 | 60 | 0.0 | 36 / 110 | 46 | 30 |
<!-- end:busy -->

</details>

### What the answer depends on

![Difference in landed batches by scenario](img/phase15-sensitivity.svg)

**Planning time per batch** is the largest unknown for big groups. In 14 reference groups of 1 to 9 batches the slope is −6.9 s per batch, 95 % interval −34 to +12. The data neither show nor exclude a moderate cost.

<!-- table:member -->
| Planning, s per batch in the group | Distributed, batches in 12 h | Shards land site claims | Single ≤ 12 | Single ≤ 32 | Single ≤ 32, touched batch leaves | Single ≤ 32 with site claims | Proposed (both) |
|---|---|---|---|---|---|---|---|
| 0 | 236.4 | +7.1 [+6.3, +8.0] | −15.7 [−19.1, −12.5] | −4.5 [−7.8, −1.5] | +0.5 [−0.9, +1.9] | +9.8 [+8.2, +11.3] | +8.6 [+7.4, +9.8] |
| 5 | 237.1 | +6.1 [+5.2, +6.9] | −36.2 [−40.4, −31.9] | −64.1 [−72.1, −56.8] | −1.8 [−3.5, −0.2] | −7.5 [−10.6, −4.5] | +7.9 [+6.8, +9.2] |
| 10 | 236.4 | +6.5 [+5.5, +7.5] | −56.8 [−61.5, −52.1] | −137.7 [−144.5, −131.0] | −0.4 [−1.8, +1.1] | −62.6 [−69.2, −56.2] | +7.7 [+6.5, +8.9] |
| 15 | 235.8 | +6.9 [+6.0, +7.9] | −74.0 [−79.0, −68.8] | −165.3 [−170.6, −159.7] | −0.8 [−2.4, +0.8] | −119.8 [−126.3, −112.8] | +8.3 [+7.0, +9.5] |
| 20 | 234.9 | +7.3 [+6.3, +8.3] | −97.1 [−101.7, −92.5] | −190.7 [−194.9, −186.4] | −0.4 [−1.9, +1.2] | −158.0 [−163.4, −152.8] | +7.7 [+6.3, +8.9] |
| 30 | 234.2 | +6.7 [+5.8, +7.7] | −129.6 [−133.5, −125.8] | −207.0 [−210.6, −203.2] | −2.7 [−4.2, −1.2] | −191.0 [−194.9, −187.0] | +7.8 [+6.5, +9.2] |
| 45 | 230.8 | +8.6 [+7.3, +10.0] | −157.3 [−161.0, −153.3] | −211.8 [−214.8, −208.8] | −1.9 [−3.7, −0.4] | −206.8 [−209.6, −204.2] | +10.3 [+8.9, +11.7] |
| 60 | 228.2 | +7.5 [+5.9, +9.0] | −176.0 [−179.1, −172.9] | −214.3 [−216.6, −211.9] | −2.7 [−4.5, −0.7] | −211.4 [−213.7, −209.0] | +11.2 [+9.7, +12.9] |
<!-- end:member -->

If a whole group must be planned again when one batch is touched, 5 to 10 s per batch ruin large groups: by the time the new plan is ready, something else has been touched. Letting the touched batch leave removes that loop. At today's load the rule is insurance, not a gain.

**The proposal lands fewer batches than today** when reads may hang again (REST reads off), when groups are limited to 8 or fewer, when the site lanes do not react to main, and from 132 batches per hour (in 4-hour runs from 176). At 88 per hour it is level with today over 12 hours, but falling behind by the end. Shards that also land site claims beat it in all these cases, and also over 12 hours at 88 batches per hour or with groups of up to 12, with a group wait of 30 s or less, and when other writers push every 45 s.

<details><summary>Table: every screened scenario, 4 hours at 22 batches per hour unless stated</summary>

<!-- table:screening -->
| Scenario | Distributed, batches | Shards land site claims | Single ≤ 12 | Single ≤ 32 | Single ≤ 32 with site claims | Proposed | Proposed against shards landing site claims | Reads per batch, site lanes included, today → proposed |
|---|---|---|---|---|---|---|---|---|
| Reference: 22 batches/h, 14 machines | 63.1 | +5.1 [+4.4, +6.0] | −5.2 [−7.1, −3.3] | −0.5 [−2.7, +1.8] | +8.2 [+6.9, +9.7] | +7.1 [+6.1, +8.4] | +2.0 [+1.0, +3.0] | 21.8 → 2.7 |
| 44 batches/h | 113.8 | +16.8 [+15.3, +18.3] | −27.5 [−31.1, −23.9] | −12.1 [−17.0, −7.0] | +14.6 [+10.8, +18.5] | +24.3 [+22.0, +26.4] | +7.5 [+5.3, +9.6] | 15.7 → 1.4 |
| 88 batches/h | 206.0 | +39.3 [+36.5, +42.3] | −104.4 [−109.6, −99.3] | −76.6 [−84.0, −69.6] | −16.3 [−23.8, −8.4] | +39.9 [+34.3, +45.3] | +0.5 [−4.8, +5.9] | 9.4 → 0.8 |
| Groups of 8 at most | 63.1 | +5.0 [+4.3, +5.9] | −8.0 [−10.0, −6.1] | −6.7 [−8.4, −5.0] | −5.1 [−6.5, −3.5] | −8.2 [−10.1, −6.4] | −13.3 [−15.2, −11.4] | 21.8 → 3.6 |
| Groups of 16 at most | 63.1 | +5.1 [+4.4, +6.0] | −2.0 [−3.9, −0.1] | +0.6 [−1.3, +2.5] | +6.3 [+4.8, +7.8] | +5.5 [+4.4, +6.8] | +0.4 [−0.6, +1.5] | 21.8 → 2.8 |
| Planning takes half the time | 67.8 | +4.6 [+4.0, +5.3] | +1.1 [−0.3, +2.4] | +0.6 [−1.4, +2.4] | +9.4 [+8.4, +10.4] | +7.6 [+6.7, +8.6] | +3.0 [+2.2, +3.8] | 22.5 → 2.5 |
| Planning takes twice the time | 54.3 | +3.6 [+2.6, +4.5] | −8.8 [−11.2, −6.7] | −9.3 [−11.9, −6.6] | +2.9 [+0.8, +5.1] | +3.0 [+1.5, +4.6] | −0.6 [−2.1, +1.0] | 20.8 → 2.7 |
| Planning +15 s per batch | 63.2 | +4.6 [+3.9, +5.3] | −16.6 [−18.9, −14.3] | −30.0 [−32.6, −27.3] | −17.0 [−19.4, −14.3] | +5.1 [+4.1, +6.3] | +0.5 [−0.5, +1.6] | 21.7 → 2.7 |
| Planning +60 s per batch | 60.5 | +4.4 [+3.5, +5.4] | −39.3 [−41.1, −37.5] | −47.4 [−49.0, −45.8] | −44.1 [−45.8, −42.6] | +4.2 [+3.0, +5.4] | −0.2 [−1.5, +1.1] | 22.0 → 2.7 |
| Planning times of the second run | 67.0 | +5.0 [+4.2, +5.7] | −4.8 [−6.7, −2.9] | −2.1 [−4.3, −0.0] | +6.4 [+5.0, +7.9] | +8.0 [+7.0, +9.0] | +3.0 [+2.2, +3.9] | 22.4 → 2.6 |
| No push touches another plan | 65.5 | +4.2 [+3.5, +4.9] | +6.8 [+5.8, +7.8] | +7.9 [+6.8, +9.0] | +11.1 [+10.1, +12.0] | +11.1 [+10.1, +12.0] | +6.9 [+6.1, +7.7] | 21.3 → 2.3 |
| Other pushes every 45 s | 51.0 | +11.3 [+10.4, +12.2] | −20.9 [−23.1, −18.7] | −20.2 [−22.9, −17.5] | +3.0 [+0.8, +5.3] | +1.6 [−0.2, +3.4] | −9.8 [−11.4, −8.1] | 42.9 → 4.0 |
| Other pushes every 180 s | 69.4 | +1.2 [+0.6, +1.8] | +2.0 [+0.7, +3.1] | +2.9 [+1.6, +4.0] | +5.4 [+4.3, +6.4] | +4.9 [+4.0, +5.8] | +3.7 [+2.9, +4.5] | 12.7 → 2.2 |
| 30 % of reads refused | 57.9 | +6.6 [+5.7, +7.4] | −8.8 [−11.0, −6.8] | −4.9 [−7.3, −2.4] | +7.8 [+6.2, +9.5] | +7.4 [+6.0, +8.8] | +0.8 [−0.4, +2.1] | 25.1 → 2.8 |
| 30 % of pushes refused | 59.7 | +6.7 [+5.8, +7.5] | −7.4 [−9.5, −5.3] | −3.8 [−6.0, −1.3] | +8.0 [+6.3, +9.8] | +6.5 [+5.1, +7.8] | −0.2 [−1.6, +1.2] | 25.9 → 2.9 |
| Publisher (or shard 0) down 300 s | 63.3 | +4.8 [+4.1, +5.6] | −4.3 [−6.2, −2.4] | −3.7 [−6.0, −1.6] | +8.3 [+7.0, +9.6] | +6.7 [+5.5, +7.9] | +1.9 [+0.8, +2.9] | 21.6 → 2.5 |
| Reads may hang (REST reads off) | 54.7 | +4.2 [+3.3, +5.0] | −14.6 [−17.0, −12.2] | −11.2 [−14.3, −8.4] | +0.4 [−2.5, +2.9] | −2.6 [−4.8, −0.5] | −6.8 [−8.9, −4.8] | 18.2 → 2.4 |
| No hanging pushes | 71.0 | +1.1 [+0.6, +1.7] | −1.2 [−2.3, +0.1] | +0.5 [−0.8, +1.7] | +4.5 [+3.5, +5.4] | +3.1 [+2.3, +3.9] | +2.0 [+1.2, +2.9] | 14.6 → 2.6 |
| Site lanes push at fixed times | 66.0 | +0.6 [+0.2, +1.0] | −4.7 [−6.5, −3.1] | −2.1 [−4.1, −0.1] | −2.1 [−4.1, −0.1] | −2.8 [−4.0, −1.4] | −3.4 [−4.6, −1.9] | 11.6 → 2.9 |
| 176 batches/h | 338.6 | +87.6 [+82.1, +93.2] | −238.0 [−243.9, −231.8] | −204.6 [−212.2, −195.9] | −141.9 [−150.8, −133.5] | −51.4 [−63.2, −41.0] | −139.1 [−150.0, −128.8] | 5.6 → 0.8 |
| Checkers always have work, 4 machines | 30.7 | +2.2 [+1.6, +2.9] | +3.2 [+2.2, +4.4] | +3.9 [+2.8, +5.0] | +6.1 [+5.1, +7.2] | +4.7 [+3.7, +5.8] | +2.5 [+1.5, +3.5] | 17.2 → 4.9 |
| Checkers always have work, 10 machines | 72.5 | +9.2 [+8.2, +10.3] | +4.1 [+0.9, +7.3] | +9.9 [+6.4, +13.6] | +31.7 [+29.0, +34.2] | +32.5 [+30.3, +34.5] | +23.2 [+21.4, +25.2] | 11.5 → 1.8 |
| Checkers always have work, 13 machines | 92.0 | +11.3 [+10.1, +12.5] | −5.9 [−9.8, −2.5] | +15.7 [+11.0, +20.4] | +42.4 [+38.7, +45.7] | +47.4 [+45.1, +49.8] | +36.2 [+34.0, +38.4] | 10.9 → 1.4 |
| Checkers always have work, 14 machines | 96.9 | +13.8 [+12.5, +15.0] | −6.0 [−9.8, −2.2] | +7.6 [+2.6, +12.7] | +43.5 [+39.5, +47.2] | +53.8 [+51.3, +56.3] | +40.0 [+37.8, +42.3] | 10.9 → 1.3 |
| Checkers always have work, 20 machines | 128.0 | +22.7 [+21.1, +24.1] | −29.8 [−34.3, −25.6] | −8.3 [−14.7, −1.9] | +46.6 [+40.3, +53.4] | +82.9 [+79.1, +87.0] | +60.2 [+56.3, +64.3] | 11.2 → 1.0 |
| Group waits 0 s | 62.8 | +5.3 [+4.6, +6.0] | −3.9 [−6.0, −1.9] | −3.8 [−6.1, −1.3] | +7.0 [+5.4, +8.5] | +2.6 [+1.4, +4.0] | −2.7 [−4.0, −1.3] | 26.2 → 3.4 |
| Group waits 30 s | 63.1 | +4.9 [+4.1, +5.7] | −3.5 [−5.4, −1.7] | −2.4 [−4.7, −0.3] | +6.2 [+4.7, +7.7] | +3.6 [+2.3, +4.8] | −1.4 [−2.5, −0.1] | 25.9 → 3.3 |
| Group waits 60 s | 63.1 | +4.9 [+4.1, +5.7] | −3.9 [−5.8, −1.9] | −2.9 [−5.0, −0.8] | +7.8 [+6.3, +9.1] | +4.5 [+3.4, +5.7] | −0.4 [−1.4, +0.8] | 25.9 → 3.2 |
| Group waits 120 s | 63.2 | +4.9 [+4.1, +5.6] | −2.7 [−4.7, −0.7] | −3.1 [−5.1, −1.1] | +7.2 [+5.8, +8.8] | +3.7 [+2.5, +5.0] | −1.1 [−2.3, +0.1] | 25.4 → 3.2 |
| Group waits 300 s | 62.5 | +5.7 [+4.8, +6.7] | −0.5 [−2.3, +1.3] | +0.1 [−2.4, +2.4] | +8.8 [+7.4, +10.3] | +7.7 [+6.6, +8.9] | +2.0 [+0.8, +3.1] | 25.0 → 2.7 |
| Group waits 900 s | 63.1 | +5.1 [+4.4, +6.0] | −5.2 [−7.1, −3.3] | −0.9 [−3.0, +1.1] | +7.9 [+6.6, +9.2] | +8.0 [+6.9, +9.1] | +2.9 [+1.7, +4.1] | 21.8 → 1.6 |
| Everything refused for 60 s | 63.4 | +5.2 [+4.4, +6.0] | −4.5 [−6.3, −2.7] | −1.6 [−3.9, +0.6] | +8.0 [+6.7, +9.4] | +6.7 [+5.7, +7.9] | +1.6 [+0.5, +2.8] | 21.9 → 2.7 |
| Everything refused for 180 s | 63.4 | +4.6 [+3.9, +5.3] | −5.1 [−7.1, −3.2] | −1.0 [−3.3, +1.1] | +7.6 [+6.2, +9.0] | +6.4 [+5.2, +7.5] | +1.8 [+0.6, +2.9] | 22.2 → 2.7 |
| Everything refused for 300 s | 63.4 | +5.1 [+4.4, +5.9] | −6.3 [−8.2, −4.2] | −3.3 [−5.7, −1.0] | +8.0 [+6.5, +9.5] | +5.7 [+4.5, +7.0] | +0.6 [−0.6, +1.7] | 22.3 → 2.7 |
| Outage 60 s | 63.4 | +5.1 [+4.3, +5.8] | −4.7 [−6.7, −2.6] | −3.8 [−6.0, −1.5] | +6.7 [+5.0, +8.2] | +6.6 [+5.4, +7.8] | +1.5 [+0.5, +2.6] | 21.6 → 2.6 |
| Outage 180 s | 63.5 | +4.8 [+4.0, +5.5] | −3.8 [−5.7, −1.9] | −2.9 [−5.1, −0.6] | +7.6 [+6.3, +9.0] | +6.8 [+5.7, +7.8] | +2.0 [+1.0, +3.0] | 21.6 → 2.5 |
| 10 % of reads refused | 61.9 | +5.7 [+4.9, +6.5] | −4.4 [−6.2, −2.5] | −0.6 [−3.0, +1.6] | +7.5 [+5.6, +9.2] | +6.9 [+5.4, +8.4] | +1.3 [+0.0, +2.5] | 22.7 → 2.7 |
| 10 % of pushes refused | 62.4 | +4.8 [+4.0, +5.6] | −5.2 [−6.9, −3.4] | −2.9 [−5.1, −0.8] | +7.0 [+5.4, +8.5] | +6.9 [+5.6, +8.2] | +2.1 [+0.8, +3.3] | 22.9 → 2.7 |
| Planning +5 s per batch | 63.3 | +5.5 [+4.6, +6.2] | −6.4 [−8.2, −4.5] | −13.6 [−15.8, −11.2] | +3.0 [+1.1, +5.0] | +5.7 [+4.4, +6.9] | +0.2 [−0.9, +1.3] | 21.6 → 2.7 |
| Planning +10 s per batch | 63.2 | +4.7 [+3.9, +5.4] | −11.7 [−14.0, −9.7] | −22.2 [−24.9, −19.7] | −7.3 [−9.6, −5.2] | +5.8 [+4.7, +7.0] | +1.1 [+0.2, +2.1] | 21.8 → 2.7 |
| Planning +20 s per batch | 62.8 | +4.5 [+3.7, +5.3] | −20.4 [−22.9, −18.3] | −34.8 [−37.4, −32.2] | −23.9 [−26.7, −21.3] | +5.5 [+4.2, +6.8] | +1.0 [−0.2, +2.2] | 21.8 → 2.7 |
| Planning +30 s per batch | 61.6 | +5.3 [+4.4, +6.1] | −27.4 [−29.6, −25.3] | −40.0 [−42.2, −37.8] | −34.3 [−36.6, −31.9] | +5.5 [+4.4, +6.7] | +0.2 [−0.8, +1.3] | 21.9 → 2.7 |
| Planning +45 s per batch | 60.3 | +5.7 [+5.0, +6.5] | −34.0 [−35.9, −32.1] | −44.9 [−46.7, −43.0] | −42.1 [−43.9, −40.1] | +4.8 [+3.6, +6.0] | −1.0 [−2.1, +0.2] | 22.1 → 2.7 |
| Planning takes a tenth of the time | 70.9 | +4.2 [+3.6, +4.8] | +3.6 [+2.3, +4.8] | +4.9 [+3.5, +6.2] | +9.1 [+8.3, +9.9] | +8.6 [+7.7, +9.4] | +4.4 [+3.7, +5.1] | 22.9 → 2.5 |
| Planning takes a quarter of the time | 69.7 | +4.7 [+4.0, +5.4] | +2.6 [+1.2, +4.0] | +3.7 [+2.3, +5.1] | +8.8 [+7.9, +9.7] | +8.3 [+7.4, +9.2] | +3.7 [+2.9, +4.4] | 22.8 → 2.5 |
| Pushes answered within 30 s | 67.1 | +2.9 [+2.2, +3.7] | −2.7 [−4.4, −1.0] | −0.5 [−2.5, +1.3] | +6.2 [+5.0, +7.4] | +4.5 [+3.5, +5.4] | +1.6 [+0.7, +2.5] | 18.8 → 2.6 |
| Groups of 1 | 50.1 | −2.0 [−2.6, −1.4] | −35.5 [−36.2, −34.8] | −35.5 [−36.2, −34.8] | −35.8 [−36.5, −35.2] | −35.8 [−36.5, −35.2] | −33.8 [−34.5, −33.1] | 35.0 → 16.1 |
| Groups of 4 at most | 63.2 | +4.8 [+4.0, +5.7] | −20.1 [−21.7, −18.4] | −24.0 [−25.3, −22.5] | −24.6 [−26.0, −23.3] | −31.4 [−32.8, −30.0] | −36.2 [−37.6, −34.7] | 21.9 → 6.6 |
| Groups of 32 at most | 63.1 | +5.1 [+4.4, +6.0] | −0.9 [−3.0, +1.1] | −0.5 [−2.7, +1.8] | +8.2 [+6.9, +9.7] | +7.1 [+6.1, +8.4] | +2.0 [+1.0, +3.0] | 21.8 → 2.7 |
| Twice as many site claims | 60.5 | +8.1 [+7.3, +9.0] | −7.8 [−9.8, −5.7] | −3.1 [−5.6, −0.7] | +13.2 [+12.0, +14.4] | +13.1 [+12.1, +14.2] | +5.0 [+4.1, +5.9] | 31.2 → 2.5 |
| Site claims can be touched too | 63.6 | +4.5 [+3.8, +5.3] | −2.5 [−4.2, −0.6] | −1.2 [−3.1, +0.8] | +5.2 [+3.7, +6.6] | +5.9 [+4.7, +7.1] | +1.3 [+0.2, +2.5] | 21.5 → 2.7 |
| No other pushes at all | 73.7 | +0.0 [−0.0, +0.1] | +4.2 [+3.4, +5.0] | +6.1 [+5.4, +6.9] | +6.1 [+5.4, +6.9] | +5.9 [+5.2, +6.6] | +5.8 [+5.1, +6.6] | 4.9 → 1.1 |
| Handoff takes 30 s, checkers always have work | 96.9 | +13.8 [+12.5, +15.0] | −5.2 [−9.2, −1.5] | +5.2 [+0.3, +10.2] | +40.4 [+36.5, +44.2] | +49.4 [+46.9, +51.9] | +35.6 [+33.4, +38.0] | 10.9 → 1.3 |
<!-- end:screening -->

</details>

### Real Git processes

Local Git measurement, 4 virtual hours per run, 12 paired seeds per scenario. With so few pairs the intervals are probably too narrow.

<!-- table:git -->
| Scenario | Architecture | Pairs | Batches landed in 4 h | Against today [95 %] | Against shards landing site claims [95 %] | Reads per batch, without site lanes | Lost races | Model, mean of 40 runs on the same input | Model minus Git [95 %] | Reads: Git, model minus Git [95 %] | Safety violations |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 22 batches/h | Distributed, as today | 12 | 61.2 |  |  | 14.8 | 168.5 | 61.0 | −0.1 [−2.2, +1.8] | 905, −86.6 [−123.8, −45.3] | 0 |
| 22 batches/h | Distributed, checks kept, shards also land site claims | 12 | 68.0 | +6.8 [+3.3, +10.4] |  | 13.3 | 160.3 | 66.8 | −1.2 [−2.7, +0.2] | 907, −67.4 [−102.9, −35.3] | 0 |
| 22 batches/h | Single, 4 planners, groups up to 12 | 12 | 60.6 | −0.6 [−4.8, +3.5] | −7.4 [−11.8, −3.2] | 2.0 | 14.3 | 56.7 | −3.9 [−8.3, +0.6] | 119, +2.4 [−7.2, +11.5] | 0 |
| 22 batches/h | Single, 4 planners, groups up to 32 | 12 | 60.0 | −1.2 [−7.6, +5.4] | −8.0 [−14.9, −1.1] | 2.7 | 18.3 | 60.5 | +0.5 [−5.9, +6.8] | 162, +1.0 [−10.7, +12.0] | 0 |
| 22 batches/h | Proposed: as above, a touched batch leaves the group | 12 | 71.1 | +9.9 [+4.6, +16.1] | +3.1 [−0.3, +7.0] | 2.6 | 19.9 | 68.9 | −2.2 [−5.9, +1.6] | 183, +1.6 [−5.9, +9.8] | 0 |
| 88 batches/h | Distributed, as today | 12 | 209.5 |  |  | 7.4 | 282.0 | 201.1 | −8.4 [−15.1, −1.1] | 1,541, −226.2 [−290.3, −160.6] | 0 |
| 88 batches/h | Distributed, checks kept, shards also land site claims | 12 | 242.0 | +32.5 [+24.1, +40.5] |  | 5.4 | 223.4 | 242.2 | +0.2 [−5.3, +6.3] | 1,296, −117.8 [−151.3, −86.2] | 0 |
| 88 batches/h | Single, 4 planners, groups up to 12 | 12 | 95.0 | −114.5 [−134.4, −94.8] | −147.0 [−164.4, −128.1] | 1.6 | 15.4 | 99.6 | +4.6 [−13.7, +23.7] | 152, −0.7 [−15.6, +13.4] | 0 |
| 88 batches/h | Single, 4 planners, groups up to 32 | 12 | 113.9 | −95.6 [−114.2, −74.8] | −128.1 [−149.7, −106.0] | 1.4 | 11.3 | 122.6 | +8.7 [−15.6, +31.6] | 157, +2.2 [−7.2, +12.9] | 0 |
| 88 batches/h | Proposed: as above, a touched batch leaves the group | 12 | 247.8 | +38.2 [+22.4, +54.4] | +5.8 [−11.8, +24.2] | 0.8 | 22.7 | 243.2 | −4.6 [−19.9, +10.9] | 200, +5.8 [−2.1, +12.7] | 0 |
| 10 % reads and pushes refused | Distributed, as today | 12 | 58.2 |  |  | 17.5 | 154.6 | 59.1 | +0.9 [−1.2, +2.8] | 1,017, −162.4 [−221.4, −109.8] | 0 |
| 10 % reads and pushes refused | Distributed, checks kept, shards also land site claims | 12 | 65.1 | +6.8 [+3.1, +10.3] |  | 15.0 | 137.1 | 65.5 | +0.4 [−2.1, +3.2] | 975, −90.6 [−135.7, −46.7] | 0 |
| 10 % reads and pushes refused | Single, 4 planners, groups up to 12 | 12 | 50.4 | −7.8 [−14.7, −0.8] | −14.7 [−22.4, −6.8] | 2.5 | 14.3 | 52.1 | +1.7 [−4.6, +7.5] | 128, −0.9 [−10.4, +7.7] | 0 |
| 10 % reads and pushes refused | Single, 4 planners, groups up to 32 | 12 | 55.2 | −3.0 [−13.9, +6.9] | −9.8 [−21.0, −0.1] | 3.1 | 16.6 | 56.2 | +0.9 [−6.9, +9.2] | 169, −2.6 [−14.1, +10.7] | 0 |
| 10 % reads and pushes refused | Proposed: as above, a touched batch leaves the group | 12 | 69.4 | +11.2 [+7.3, +15.7] | +4.3 [+0.2, +8.4] | 2.8 | 18.7 | 66.4 | −3.0 [−6.0, −0.6] | 192, −3.2 [−7.2, +0.9] | 0 |
| 1,800 s outage, 10 % lost answers | Distributed, as today | 12 | 61.8 |  |  | 14.8 | 163.5 | 61.1 | −0.7 [−3.2, +1.8] | 917, −103.4 [−164.0, −44.9] | 0 |
| 1,800 s outage, 10 % lost answers | Distributed, checks kept, shards also land site claims | 12 | 67.0 | +5.2 [+2.8, +7.8] |  | 13.4 | 153.7 | 66.4 | −0.6 [−2.1, +0.6] | 896, −61.2 [−104.6, −12.3] | 0 |
| 1,800 s outage, 10 % lost answers | Single, 4 planners, groups up to 12 | 12 | 56.3 | −5.4 [−12.6, +2.8] | −10.7 [−17.6, −2.4] | 1.9 | 12.0 | 52.2 | −4.1 [−10.2, +2.0] | 107, −1.5 [−8.3, +4.9] | 0 |
| 1,800 s outage, 10 % lost answers | Single, 4 planners, groups up to 32 | 12 | 45.9 | −15.8 [−23.8, −6.2] | −21.1 [−28.5, −12.6] | 3.0 | 15.3 | 54.6 | +8.7 [−1.5, +17.4] | 139, +2.0 [−9.5, +12.9] | 0 |
| 1,800 s outage, 10 % lost answers | Proposed: as above, a touched batch leaves the group | 12 | 69.9 | +8.2 [+0.3, +14.8] | +2.9 [−3.2, +7.8] | 2.2 | 16.4 | 68.2 | −1.7 [−6.3, +3.8] | 157, +2.8 [−3.4, +8.7] | 0 |
| 300 s everything refused | Distributed, as today | 12 | 62.7 |  |  | 14.3 | 160.1 | 60.3 | −2.4 [−4.5, −0.5] | 894, −55.5 [−96.3, −14.5] | 0 |
| 300 s everything refused | Distributed, checks kept, shards also land site claims | 12 | 67.6 | +4.9 [+2.7, +7.2] |  | 13.4 | 153.8 | 66.8 | −0.8 [−2.3, +0.8] | 905, −47.9 [−83.2, −14.0] | 0 |
| 300 s everything refused | Single, 4 planners, groups up to 12 | 12 | 55.5 | −7.2 [−14.9, +0.7] | −12.1 [−20.2, −3.8] | 2.2 | 14.9 | 56.0 | +0.5 [−7.8, +8.5] | 123, −1.6 [−11.2, +6.5] | 0 |
| 300 s everything refused | Single, 4 planners, groups up to 32 | 12 | 58.3 | −4.3 [−14.8, +5.4] | −9.2 [−20.2, +1.2] | 2.8 | 19.0 | 59.5 | +1.1 [−8.8, +11.3] | 165, −2.2 [−16.8, +9.4] | 0 |
| 300 s everything refused | Proposed: as above, a touched batch leaves the group | 12 | 69.8 | +7.1 [+1.4, +13.2] | +2.2 [−2.6, +7.4] | 2.6 | 19.6 | 69.0 | −0.8 [−5.5, +3.6] | 181, +2.7 [−4.6, +11.3] | 0 |
<!-- end:git -->

- **Safety:** in 300 runs no batch landed twice, on an outdated check, or without the publisher or shard knowing it. Nothing was reported as landed that was not on main.
- **The ranking is the one of the model.** At 22 per hour the proposal lands 9.9 batches more than today in four hours, and 3.1 more than shards that land site claims, which these 12 pairs cannot tell from zero. At 88 per hour the variants without site claims fall far behind.
- **Agreement with the model:** on average over all scenarios, landed batches differ by about 1 % and pushes by about 3 %. Single cells differ by up to 9 batches, most of them with wide intervals. In 3 of 25 comparisons the interval for landed batches excludes zero. That is agreement on average, not proof of it in every cell.
- **Reads** agree for every single publisher. For the distributed designs Git counts about 10 % more. We attribute most of this to the test program: after a group is given up and when the time is over, it looks at main once for every earlier push, while upstream looks once. The headline uses the model's lower number, so this does not flatter the publisher.
- **How we compared:** at first we set one model run against one Git run per seed. Two such runs differ widely by chance, so after seeing those results we switched to the mean of 40 model runs on the same input. The comparison with single runs is stored too (`one_draw_minus_git` in [`git.json`](../benchmarks/publisher/results/git.json)). There the interval excludes zero in 2 of 25 cells.

Measured cost of one run at 22 batches per hour:

<!-- table:cost -->
| Architecture | HTTP requests | MB from server | MB to server | Client CPU s | Server CPU s | Peak RSS of one process, MB | Queue file, KB | Bundles, KB | Handoff P50 / P95, ms |
|---|---|---|---|---|---|---|---|---|---|
| Distributed, as today | 3,009 | 5.08 | 1.04 | 47.2 | 15.9 | 30 | 0 | 0 | 0 / 0 |
| Distributed, checks kept, shards also land site claims | 1,866 | 3.56 | 0.73 | 29.3 | 10.1 | 30 | 0 | 0 | 0 / 0 |
| Single, 4 planners, groups up to 12 | 1,094 | 2.28 | 0.47 | 20.1 | 6.2 | 31 | 58 | 192 | 7 / 40 |
| Single, 4 planners, groups up to 32 | 1,180 | 2.10 | 0.52 | 21.1 | 6.2 | 31 | 62 | 192 | 7 / 44 |
| Proposed: as above, a touched batch leaves the group | 395 | 0.46 | 0.33 | 12.5 | 2.0 | 31 | 375 | 211 | 7 / 41 |
<!-- end:cost -->

The handoff is cheap: 7 ms in the median on a local disk, and about 0.6 MB of queue and bundles for 90 batches. The proposal needs about an eighth of today's HTTP requests and a quarter of the client CPU time. Site lanes are included in both. Batches here are tiny, so bytes and CPU seconds only show the direction. Network time and real proof sizes are not covered.

### Outages and recovery

Simulation, 22 batches per hour. In the distributed rows one shard of 14 is down, in the single rows the publisher, so the failures are not equally likely or equally wide.

<!-- table:outage -->
| Outage, s | Architecture | Batches landed in 12 h | Wait P50, min | Wait P95, min | Mean wait incl. open, min | Checks lost |
|---|---|---|---|---|---|---|
| 0 | Distributed, as today | 236.4 | 57 | 159 | 66 | 25.0 |
| 0 | Distributed, checks kept, shards also land site claims | 243.5 | 49 | 113 | 53 | 0.0 |
| 0 | Single, 4 planners, groups up to 32 | 231.9 | 52 | 175 | 70 | 0.0 |
| 0 | Proposed: as above, a touched batch leaves the group | 245.0 | 37 | 123 | 48 | 0.0 |
| 300 | Distributed, as today | 236.8 | 56 | 156 | 65 | 25.1 |
| 300 | Distributed, checks kept, shards also land site claims | 243.6 | 49 | 113 | 53 | 1.4 |
| 300 | Single, 4 planners, groups up to 32 | 232.5 | 54 | 194 | 74 | 0.0 |
| 300 | Proposed: as above, a touched batch leaves the group | 245.1 | 37 | 125 | 48 | 0.0 |
| 1,800 | Distributed, as today | 236.6 | 56 | 156 | 66 | 25.0 |
| 1,800 | Distributed, checks kept, shards also land site claims | 243.5 | 49 | 114 | 54 | 1.4 |
| 1,800 | Single, 4 planners, groups up to 32 | 231.2 | 57 | 210 | 80 | 0.0 |
| 1,800 | Proposed: as above, a touched batch leaves the group | 244.9 | 38 | 129 | 50 | 0.0 |
| 7,200 | Distributed, as today | 237.0 | 57 | 163 | 67 | 26.0 |
| 7,200 | Distributed, checks kept, shards also land site claims | 243.5 | 49 | 118 | 55 | 1.4 |
| 7,200 | Single, 4 planners, groups up to 32 | 221.4 | 76 | 286 | 109 | 0.0 |
| 7,200 | Proposed: as above, a touched batch leaves the group | 245.8 | 47 | 195 | 67 | 0.0 |
<!-- end:outage -->

Nothing checked is lost with a single publisher, but everything waits while it is down. After two hours of outage the proposal had caught up by the end of the 12 hours. Its mean wait was then the same as today's (67 minutes), its P95 longer (195 against 163).

**Recovery tests with real process kills.** 1,800 of 1,800 accepted batches were published exactly once over 300 random runs with 641 kills, 74 of them of checkers. None was lost, doubled or published on an outdated check. Median recovery was 1.1 s, P95 2.6 s, on local disk. The tests first found a real defect: a push that reached main *after* recovery had judged it missing led to a second publication. The publisher now looks for the batch's head in main's history before it plans. Six deliberately broken variants were all caught by the audit.

## Risks and limitations

- **No production measurement.** Everything about a single publisher is simulated or local. GitHub may treat one busy pusher differently from fourteen machines.
- **Two runs within about nine hours.** Commit lists were incomplete for part of each window.
- **The model is too fast and its waits are too long** in the replay of both runs. Its error for a single publisher is unknown.
- **Groups above 12 are an extrapolation.**
- **A site claim counts as one member of a group.** Real claims can hold up to 200 files, so they may take longer to plan and be touched more often.
- **How upstream's own publisher forms groups is not known to us.** In the scripts we read, each batch is offered to it as a request of its own.
- **Touched plans** are counted from "planned again" messages. One message can stand for several pushes, so the rate is probably too high, which hurts large groups.
- **The proposed variant was designed during this study.**
- **Single point of failure.** Tests cover process kills, not power loss or a lost disk. A second publisher needs the fencing that the test queue has.
- **Not covered:** a pull request closed or moved after the handoff. Upstream checks this right before a push. A publisher must keep doing so. Whether a shard may land a site claim under upstream's rules was not examined either.
- **The local checker is synthetic.** The tests show that no batch lands on an unchecked dependency version, not that Lean accepts it.

## Independent review

A separate reviewer without knowledge of the implementation examined code, fairness, statistics and claims, twice. The objections changed the conclusions, not only the wording:

- **First review:** equal number of machines, checks kept as a second baseline, planning time by group size as a main question, touched plans by batch and by every writer, 12-hour runs, the loop's deadline in the replay.
- **Second review:** the synthetic runs held twice as many site claims as observed. The control in which shards land the site claims was missing. Without it, the whole gain had been credited to the single publisher.

Comparing the model with the Git benchmark found five more errors. One gave the publisher free plans after a failed landing. In the Git benchmark, shards started the group wait too late, and so read and pushed too rarely. All were corrected and everything was run again.
- **Third review:** "publish after fixes". It confirmed the calculations and corrected claims: what shards already do with site claims today, the range of the read saving, what a publisher for the shards alone can do, and how little the stop rules prove.

The reviewer saw this report before the last Git campaign and did not check its numbers.

## Recommendation: a pilot in four steps

1. **Measure for a day, change nothing.** Log the start and end of planning with the group size, and when each site claim is ready and lands. These are the two inputs this study had to reconstruct.
2. **Decide what the problem is.** If it is waiting, hand *checked* site claims to the shards first, and keep the checks of groups that lost their races (`BATCH_LAND_KEEP` covers only landings that could not read main). That needs new code but no new machine. It is not the same as letting shards take whole claims, which blocked them before. Watch the wait of the site claims, which gets longer in the model.
3. **If it is load on GitHub, test the publisher in shadow.** It plans and records what it would push, while the lanes go on pushing. Let touched batches leave the group, and limit how many planned groups may wait.
4. **Then switch for one day** with `.github/publisher-lanes` set to `use` and an expiry. The switch covers all lanes, so there is no partial pilot. Start with groups of up to 12, if the publisher's group size can be set. In the 12-hour model this already cuts all reads to about an eighth and lands as many batches as today, but site claims wait longer (37 against 28 minutes). Allow 32 only if step 1 shows that planning does not get slower.

**How to judge step 4.** We tried possible rules on 200 simulated days per design, from hour 3 on. The proposal is simulated with groups of up to 32:

<!-- table:criteria -->
| Architecture | Backlog grows two hours in a row | Backlog above 2 h of supply | Backlog above 3 h of supply | Rises by over 2 batches/h for 12 h | Rises by over 3 batches/h for 12 h | Reads per batch | Mean wait of a day, min (± SD) | Site lane wait P50, min (± SD) |
|---|---|---|---|---|---|---|---|---|
| Distributed, as today | 99 % | 34 % | 0 % | 12 % | 2 % | 12.5 | 71 ± 5 | 30 ± 7 |
| Distributed, checks kept, shards also land site claims | 98 % | 2 % | 0 % | 1 % | 0 % | 11.5 | 55 ± 3 | 49 ± 3 |
| Single, 4 planners, groups up to 12 | 100 % | 97 % | 66 % | 86 % | 69 % | 1.8 | 116 ± 48 | 14 ± 1 |
| Single, 4 planners, groups up to 32 | 100 % | 94 % | 57 % | 66 % | 48 % | 2.0 | 85 ± 34 | 14 ± 1 |
| Proposed: as above, a touched batch leaves the group | 100 % | 10 % | 0 % | 4 % | 0 % | 2.3 | 50 ± 4 | 30 ± 3 |
<!-- end:criteria -->

- **Stop** if the backlog exceeds three hours of supply, or rises by more than 3 batches per hour over 12 hours. Both rarely stop a working design, but they miss a third to a half of the days on which a design falls behind, so one good day proves little. "The backlog grew for two hours in a row" does not: it happens on nearly every day, today as well.
- **Stop at once** if a batch lands twice or on an outdated check.
- **Continue** if reads per landed batch fall by at least half batches wait no longer than on comparable days before, and site claims at most 15 minutes longer. That margin is our choice. Fewer reads alone are not enough: the variants that fall behind save them too.

**Do not start** with a publisher that only replaces the shards, keeps groups of up to 12 and leaves the site lanes as they are. In the model it is worse than today.

## Reproduce

Commands, files and seeds: [`benchmarks/publisher/README.md`](../benchmarks/publisher/README.md). The rows of every reported trial are in the repository. Upstream was read through 89 REST requests in one bounded capture, without clones, fetches or retries, and all load ran against local servers.

Sources: [reference run](https://github.com/lefttosolve2/open-math-agents/actions/runs/53157679363) · [second run](https://github.com/lefttosolve2/open-math-agents/actions/runs/53168461729) · [maintainer's statement](https://github.com/lefttosolve2/open-math-agents/pull/432784#issuecomment-8293287286) · [first replay and recovery tests](SINGLE-PUBLISHER.md)
