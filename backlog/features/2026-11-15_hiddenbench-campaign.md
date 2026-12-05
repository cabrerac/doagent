---
id: "2026-11-15_hiddenbench-campaign"
title: "Run the HiddenBench pilot and campaign"
status: "Ready"
priority: "High"
created: "2026-11-15"
last_updated: "2026-12-05"
category: "features"
related_cips:
- "0017"
owner: "Christian Cabrera"
dependencies:
- "2026-11-15_trace-export-and-judge"
- "2026-11-15_decision-repeat"
tags:
- backlog
- evaluation
- hiddenbench
---

# Task: Run the HiddenBench pilot and campaign

## Description

Run HiddenBench tasks with model-backed agents who read and write only through the store.
Each fact, utterance, and vote is a record.
Each run is recorded once and read three ways.
The three-task pilot is the paper's first controlled evaluation.
It checks whether the measurements work well enough for a larger campaign.
The campaign varies discussion length, group size, visibility, and logging level.
Report what the evidence supports for each wrong vote, including when it is inconclusive.

## Acceptance Criteria

- [x] The dataset revision, its declared licence and the three focal questions are recorded below.
- [ ] Before running, fix scoring, independent games per task, repeats per condition and the call budget.
- [ ] Define how many wrong votes and how much replay stability are needed for an interpretable comparison.
- [ ] Only the evaluator sees benchmark case names, correct-answer labels and dataset-author rationales.
- [ ] A few tasks run in the benchmark's own harness with the same model, as a behaviour check.
- [ ] A same-model voter receives all facts as a solvability control.
- [ ] All three cases report failure rates, unchanged and modified repeats, and paired auditor results.
- [ ] For exposure before a vote, trace reconstruction in code is scored against the same independent key.
- [ ] The campaign reports accuracy, cost of answering, and cost of recording for each reading.
- [ ] Wrong-vote diagnoses distinguish missing evidence, wrong despite exposure, and sensitivity to others' preferences.
- [ ] Overlapping or unsupported diagnoses are reported as insufficient evidence.
- [ ] A tie between the judge and the query is reported as a tie.
- [ ] Mention matching is scored on a hand-checked sample.

## Implementation Notes

Pilot target: 5 January 2027.
The [pinned cases](https://huggingface.co/datasets/YuxuanLi1225/HiddenBench/blob/1e3c25b1fd798c6717f4df0463edd3825c8e37f9/benchmark.json) each contain four private packets.
The [dataset card](https://huggingface.co/datasets/YuxuanLi1225/HiddenBench/blob/1e3c25b1fd798c6717f4df0463edd3825c8e37f9/README.md) declares MIT for this release.

1. `evacuation_north_hill` (ID 2): which voters saw both the river-level report and the dam-release warning before voting?
   Show one vote by hand in the paper, alongside the answer, cost and limits of each auditor.
2. `weather_sensor_deployment` (ID 31): compare support for Alpha Ridge with the instability warning removed, the wind warning removed, and both removed.
3. `baker_2010` (ID 5): who saw the claim that Stevens left before the fundraising began?
   Compare votes with all copies and paraphrases of that claim withheld.

Preserve the packet allocation and log which facts were held, stated and shown before the vote.
Keep all three questions fixed before seeing results.
Use neutral case labels because even the North Hill case name reveals the answer.
Do not pass the weather-sensor author's rationale to the players or auditors.
Benchmark options and agents' own explanations remain part of the evidence.

The first configuration is four agents speaking in turn, with a vote before discussion and a vote after it.
Kimi is the first model.
A second open model is used when one is available.
Use the same evidence permissions for all auditors and show costs even when accuracy ties.
Expand if the evidence supports comparison, not because one method wins.
If the pilot is used to tune the judge or scoring, report it as exploratory and use fresh tasks for broader claims.

## Related

- [Evaluation design, measures and literature](../../cip/cip0017_link-questions-two-scenarios.md)

## Progress Updates

### 2026-11-15

Task created from the accepted CIP-0017.
Not started.
Blocked by the trace export and the decision repeat.

### 2026-12-05

The trace export and decision repeat are complete.
The cases and focal questions are selected.
Next: settle scoring, repeat counts, feasibility thresholds and budget before the first run.
The campaign remains Ready, not run.
