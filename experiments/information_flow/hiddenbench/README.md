# HiddenBench case data

`pilot_cases.json` contains three unchanged entries from the [HiddenBench dataset](https://huggingface.co/datasets/YuxuanLi1225/HiddenBench/blob/1e3c25b1fd798c6717f4df0463edd3825c8e37f9/benchmark.json) published by YuxuanLi1225.
The [dataset card](https://huggingface.co/datasets/YuxuanLi1225/HiddenBench/blob/1e3c25b1fd798c6717f4df0463edd3825c8e37f9/README.md) declares the MIT license.
See the [HiddenBench paper](https://proceedings.mlr.press/v306/li26ej.html) for the benchmark and the original studies.
The subset preserves entries 2, 31 and 5, in that order, including their private packets and evaluator metadata.
Do not pass the raw rows to a player or an auditor.

Run `python -m experiments.runners.hiddenbench_pilot` from the repository root.
The default needs no network, key or external checkout.
Use `--rounds 2` for two discussion rounds or `--output-base PATH` to choose another output directory.
Use `--dataset PATH` to read the same entries from a local copy of the full benchmark.

Each run has separate `records/`, `traces/` and `evaluator/` directories.
The first contains DOAgent session records, and the second contains the actual scripted calls.
The evaluator directory contains the answer keys and game events and is not an auditor input.
Its `case-1.json` also reports which players saw both bridge warnings before each vote.
The check recognises verbatim facts only.
Scripted votes exercise the recording path and do not measure model accuracy.

## Rehearse the measurements

Run this command from the repository root without a key or network connection:

```shell
python -m experiments.runners.hiddenbench_measure run --mode fake --games 1 --rounds 1 --repeats 1
```

The fake player votes for the first option and the fake judge abstains.
The output is a test of the measurements, not evidence about a model.
The original games, all-facts controls, repeated votes and judge readings have separate artifacts.
The all-facts control makes one private call per game using the same player model and temperature.
It supplies all distinct fact texts without a discussion or an answer key.

`capture.json` lists the saved original games and hashes of their evidence files.
`report.json` lists game-level and per-case results, including the number of independent games.
Individual accuracy counts ballots and group accuracy requires at least three correct ballots.
`audits/` compares the same judge on records and traces, direct record queries and prompt-only exposure checks.
`replays/` holds the paired inputs, outputs, counts, stated reasons and observed changes in vote shares.
Weather removes the instability warning, the wind warning and both together.
Hiring removes every visible record matched to the fundraising claim, including reviewed paraphrases.
Removing a whole utterance can remove other evidence as well.
The files identify the removed records, possible bundles and cases where nothing was removed.
The replay audit asks about observed votes, not private reasoning.

## Review a saved discussion

Capture first if you want to check what participants stated before choosing which records to withhold:

```shell
python -m experiments.runners.hiddenbench_measure capture --mode fake
python -m experiments.runners.hiddenbench_measure measure CAPTURE_DIRECTORY --reviews REVIEW_FILE --mode fake
```

Make a copy of the capture's `review-template.json` for `REVIEW_FILE`.
For each utterance you review, set `claims` to the names of the focal claims it affirms.
Use `[]` for none and leave `null` for unreviewed speech.
Set `bundled` to true if removing the whole utterance would also remove other evidence or a recommendation.
Preserve the game label, turn id and original text.
Reviewed labels provide an independent reference and can correct which messages a replay removes.
The automated auditors do not receive those labels.
Reports score mention matching only on reviewed utterances and leave unsupported answers unscored.
Measuring a saved capture runs new controls, replays and judges, never a new discussion.

## Use the university model

Use the project OpenAI-compatible client with `LITE_LLM_API_KEY` set for the university proxy.
Select `--mode kimi` and supply the agreed `--games`, `--rounds`, `--repeats` and `--max-calls` for a full run.
Use `--model`, `--judge-model` and `--temperature` to set the player, judge and player temperature.
The judge is called at temperature zero on both readings.
`capture` does not need repeats, and `measure` inherits the original player settings.
For each independent game per case, a full three-case set uses `12 * (rounds + 2)` original player calls.
It also uses three all-facts calls, 40 judge calls and `32 * repeats` replay calls.
This excludes a separate native-harness run.

`usage.jsonl` records each attempted call's role, model, time, byte counts, reported tokens and failure type.
The budget applies to one command and SDK retries are disabled for the live pilot.
Output directories are never overwritten.
A failed command retains the call journal and completed games and marks the manifest partial.
Original capture cost includes bytes and elapsed time to serialize and write each evidence file.
Those are export costs, not an estimate of overhead against an uninstrumented deployment.

For the native behaviour comparison, run `python -m experiments.information_flow.hiddenbench.native_comparison` on `native-local-games.json` from a live capture.
The importer rejects fake games.
