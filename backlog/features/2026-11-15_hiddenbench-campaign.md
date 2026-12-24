---
id: "2026-11-15_hiddenbench-campaign"
title: "Run the HiddenBench pilot and campaign"
status: "In Progress"
priority: "High"
created: "2026-11-15"
last_updated: "2026-12-24"
category: "features"
related_cips:
- "0017"
- "001A"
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
- [x] All three pinned cases run offline with private votes, ordered discussion and separate evidence exports.
- [x] The scripted North Hill before-vote exposure answer matches the independent ledger on both readings.
- [x] A fake-provider run exercises paired auditors, withholding, all-facts controls and usage accounting.
- [x] Reviewed utterances can correct replay removals without supplying answers to the auditors.
- [x] An offline importer compares raw native game ballots with the local live-game export.
- [x] Before running, fix scoring, independent games per task, repeats per condition and the call budget.
- [x] Define how many wrong votes and how much replay stability are needed for an interpretable comparison.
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
- [ ] The campaign, not the pilot, compares the baselines of CIP-001A on the same games.
- [ ] The campaign includes games with a planted false fact.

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
- [Baselines and situations from related work](../../cip/cip001A_baselines-from-related-work.md)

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

### 2026-12-05: Scripted offline games

Run `python -m experiments.runners.hiddenbench_pilot` to play all three cases without a model.
The [offline runner notes](../../experiments/information_flow/hiddenbench/README.md) describe the data and outputs.
Each game preserves four packet assignments and writes session records, actual calls and a separate evaluator ledger.
On North Hill, no voter initially saw both bridge warnings.
After the scripted discussion only p2 saw both: p2 held the dam warning and p1 shared the river report.
The record-link and prompt-only readings agreed with the evaluator on both votes.
The tests cover private votes, late facts, altered links, trace isolation and partial-run cleanup.
This is an exact-text dry run, not a result about Kimi, paraphrases or vote sensitivity.
Next: implement the controlled replays, auditor scoring and live runner, then settle the sampling and budget before collecting results.

### 2026-12-05: Replays, auditors and model runner

The [measurement runner](../../experiments/information_flow/hiddenbench/README.md) can measure an existing capture without replaying its discussion.
Weather has three removal conditions and hiring removes all matched copies of its focal claim.
Each removal has equally many unchanged-input calls.
Reports retain bundled removals, unchanged-input variation and cases where nothing was removed.
Paired judge readings and direct queries use the same questions and are scored against a separate reference.
Unreviewed speech is not treated as a verified absence.
A review template supports turn-specific labels and precision and recall on the reviewed sample.

An offline rehearsal completed six games, two per case, with two discussion rounds and two repeats per arm.
It used 96 original player calls, 128 replay calls, six all-facts controls and 80 judge calls, all simulated.
The [native comparison](../../experiments/information_flow/hiddenbench/native_comparison.py) uses the upstream raw result and reports individual and strict-majority accuracy separately.
No live Kimi or native results were collected and no human annotations are claimed.
Next: fix the sample, thresholds, review selection and call budget, including the separate native run.

### 2026-12-05: Live pilot protocol

The [frozen protocol](../../cip/cip0017_link-questions-two-scenarios.md#frozen-first-hiddenbench-pilot) was approved before the first live call.
It fixes nine local games, three native games and a ceiling of 801 live requests.
All 72 original discussion turns are selected for human review before replays and scoring.

### 2026-12-05: VM capture recovery

The VM capture `hiddenbench_kimi_capture_334ad069b9274ae0809c04e46a27b653` stopped with `BadRequestError` on `case-1-001`.
The original model ID is absent from the proxy catalogue.
The [protocol amendment](../../cip/cip0017_link-questions-two-scenarios.md#frozen-first-hiddenbench-pilot) approves `moonshotai/Kimi-K3.1-Pro` and 802 total attempts if the VM confirms one failed call and no successful calls or games.
The fresh capture still has a maximum of 144 requests.
The failed run is retained separately and does not supply pilot outcomes.

### 2026-12-06: Paused before a complete capture

No nine-game capture is complete, and no discussion has been reviewed.
`hiddenbench_kimi_capture_c0a6bf051f3a4529b8737815da357d55` saved six games and stopped on a 60-second timeout.
A later run retried that timeout once and still stopped on `case-3-001`.
`hiddenbench_kimi_capture_f09e149e77144b9ca886869038ea36dd` used a 180-second timeout and stopped because 144 attempts were exhausted.
Keep those directories.
The next capture allows 288 attempts so each of the 144 turns can be sent once more after a timeout.
The command is `capture` with `moonshotai/Kimi-K3.1-Pro`, 3 games, 2 rounds, temperature 0.7, and `--timeout-seconds 180`.
Measurement waits until that capture is complete and all 72 turns are reviewed.
The 802-request ceiling in CIP-0017 has not been amended.
`native.py` is renamed to `native_comparison.py` locally, and `native_usage.md` is removed locally.
Neither change is committed.

### 2026-12-07: Cached replies invalidate the captures

`hiddenbench_kimi_capture_aa87cd803add4675b8863e0da3c83e9b` saved nine games with 147 attempts.
Three attempts timed out at 180 seconds and each retry succeeded.
North Hill and weather games 2 and 3 repeat game 1 exactly, with every call under 0.3 seconds.
Hiring games 2 and 3 share all prompts and differ only in p1's first vote.
The proxy served stored replies, so the games are not independent.
The same problem would make the five identical measurement repeats agree by construction.
None of the six captures is a pilot outcome, and no turn has been reviewed.
The six captures used 627 attempts.
The [replay amendment](../../cip/cip0017_link-questions-two-scenarios.md#frozen-first-hiddenbench-pilot) sets a ceiling of 1,667.
Live requests now ask for a fresh, unstored reply and a cached reply stops the run.
Next: pull on the VM, run the two-call check, then capture with `--max-calls 288`.

### 2026-12-23

The live capture `hiddenbench_kimi_capture_5d7fd7ca5d0f49f58bb6c742f7dd0f05` ran on the VM against the models on Splinter.
It saved all nine games, three for each of the three pinned cases.
The capture used 144 of its 233 allowed attempts.
All 144 calls succeeded on the first try and took between 0.8 and 128.6 seconds.
Every call in `usage.jsonl` has `cached` set to false.
The saved files match their hashes, and all 72 discussion turns are different.
The capture is complete and ready for review.
An earlier capture, `hiddenbench_kimi_capture_727153fd799947cb92957da0ba68b663`, stopped after 55 attempts and three games when its terminal closed.
It is kept and is not a pilot outcome.
The captures have used 826 of the 1,667 attempts.
Next: review all 72 discussion turns by hand.
Then run the three-way measurement, the counterfactual withholding replays, and the native comparison.
Measure on the commit that captured the games.
Report accuracy, abstentions and cost for each reading.
Conditional entropy of the cause is not reported here, because a model's vote has no known true cause.
If the pilot passes its gate, the campaign adds more tasks and a second open model.

### 2026-12-24

All 72 discussion turns of `hiddenbench_kimi_capture_5d7fd7ca5d0f49f58bb6c742f7dd0f05` were reviewed by hand.
The review file is `output/hiddenbench_review_5d7fd7ca.json`, and the scoring code accepts it.
Every turn is marked as bundled, so a changed vote can be credited to a removed message and not to one fact alone.
The fundraising claim was stated in one of the 24 hiring turns.
Next: copy the review file to the VM and run the measurement on commit `849b472`, with 5 repeats and at most 700 attempts.
The native check follows.
The frozen pilot protocol is unchanged.
The baselines of CIP-001A start with the campaign.
