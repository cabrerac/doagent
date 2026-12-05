# Compare the two HiddenBench runners

Use the authors' [`hiddenbench eval` command](https://github.com/Yassellee/HiddenBench_ICML/blob/3be6ca16973e4fb751ffc0dfb7eb11f2d28335d1/src/hiddenbench/cli.py) for the native side.
DOAgent imports the **raw output**, not `hiddenbench score` summaries or manually entered percentages.
The [simulator](https://github.com/Yassellee/HiddenBench_ICML/blob/3be6ca16973e4fb751ffc0dfb7eb11f2d28335d1/src/hiddenbench/simulator.py) saves each game's assignments, discussion, initial ballots and final ballots.
It does not save the code revision, benchmark digest, endpoint or sampling temperature.
Keep a run receipt from the collection job with the original result file.

## Collect native evidence

This example is for a future, budgeted live run.
It uses an already reviewed checkout and an upstream-compatible Python 3.11+ environment.
The DOAgent importer needs neither that environment nor network access.
Use PowerShell from the DOAgent repository root.
Set `HIDDENBENCH_CHECKOUT` and `HIDDENBENCH_PYTHON` to the checkout and its Python executable.
Set `MODEL_ID`, `MODEL_BASE_URL` and `MODEL_API_KEY` for the same deployment used in DOAgent.
Use the same configured temperature on both sides.
Choose rounds and duplications from the sampling plan before running.
Each duplication plays a fresh game per benchmark row.

```powershell
$ErrorActionPreference = 'Stop'
$src = (Resolve-Path $env:HIDDENBENCH_CHECKOUT).Path
$python = (Resolve-Path $env:HIDDENBENCH_PYTHON).Path
$revision = '3be6ca16973e4fb751ffc0dfb7eb11f2d28335d1'
$head = git -C $src rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $head -ne $revision) { throw 'Wrong upstream checkout' }
$changes = git -C $src status --porcelain
if ($LASTEXITCODE -ne 0 -or $changes) { throw 'Use an unmodified upstream checkout' }
$benchmark = (Resolve-Path 'experiments/information_flow/hiddenbench/pilot_cases.json').Path
$result = Join-Path (Get-Location) 'hiddenbench-native.json'
$receipt = [IO.Path]::ChangeExtension($result, '.receipt.json')
if ((Test-Path $result) -or (Test-Path $receipt)) { throw 'Choose fresh output paths' }
$rounds = 1
$games = 2
$seed = 2026
$temperature = 0.0
$tempArg = $temperature.ToString([Globalization.CultureInfo]::InvariantCulture)
$benchmarkHash = (Get-FileHash $benchmark -Algorithm SHA256).Hash.ToLowerInvariant()
$oldPythonPath = $env:PYTHONPATH
try {
    $env:PYTHONPATH = Join-Path $src 'src'
    & $python -B -P -m hiddenbench.cli eval --benchmark $benchmark --provider openai-compatible `
        --base-url $env:MODEL_BASE_URL --api-key-env MODEL_API_KEY --model $env:MODEL_ID `
        --profile hidden --rounds $rounds --duplications $games --seed $seed `
        --temperature $tempArg --max-workers 1 --special-agent-ratio 1 --output $result
    if ($LASTEXITCODE -ne 0) { throw 'The upstream evaluation failed' }
} finally {
    $env:PYTHONPATH = $oldPythonPath
}
$runReceipt = [ordered]@{
    repository = 'https://github.com/Yassellee/HiddenBench_ICML'
    revision = $head
    dataset_revision = '1e3c25b1fd798c6717f4df0463edd3825c8e37f9'
    benchmark_sha256 = $benchmarkHash
    output_sha256 = (Get-FileHash $result -Algorithm SHA256).Hash.ToLowerInvariant()
    provider = 'openai-compatible'
    base_url = $env:MODEL_BASE_URL
    model = $env:MODEL_ID
    temperature = $temperature
    profile = 'hidden'
    rounds = $rounds
    duplications = $games
    seed = $seed
    extra_prompt = ''
    special_agent_ratio = 1
}
$runReceipt | ConvertTo-Json | Set-Content -Encoding utf8 -Path $receipt
```

Keep the receipt separately in trusted run records.
A hash detects a changed artifact when compared to the original receipt.
Neither a receipt nor the JSON schema proves who produced the bytes.
Do not treat reconstructed receipts, test fixtures or invented local ballots as live results.
The model ID identifies the requested deployment, not a provider-signed weights revision.
Prefer a versioned ID over a moving alias.
To use the provider's default temperature, omit `--temperature` and record `null` on both sides.
Use a URL without credentials, since the report preserves the endpoint.

## Import and compare offline

```powershell
.\.wvenv\Scripts\python -B -m experiments.information_flow.hiddenbench.native hiddenbench-native.json "$env:CAPTURE_DIRECTORY/native-local-games.json"
```

In Python, call `compare_native(native_output, local_games, *, receipt=None, benchmark=DATA)`.
The receipt defaults to `hiddenbench-native.receipt.json` for the filename above.
The benchmark defaults to the bundled three-case file.
Use `--receipt` or `--benchmark` on the CLI to override those paths.
For a subset, pass the **same input file** used at collection with only unchanged pilot rows.
The byte hash must match, even across machines with different newline conventions.
Compare only matching cases: for a subset benchmark, select the local export rows with those source IDs.
Keep all independent games for those IDs, regardless of their votes.

`local_games` is a list of dictionaries, or its JSON equivalent on the CLI.
Set `CAPTURE_DIRECTORY` to the live DOAgent capture directory in the command above.
The [capture runner](DATA.md) writes `native-local-games.json` from each original game's metadata and final votes:

- `mode`: `"live"`. Scripted runs and replay calls are not independent model games.
- `game_id`: the nonempty string identifying that local run, unique within its case.
- `source_id`: integer benchmark ID, not the neutral display label.
- `dataset_revision`: the full pinned dataset revision shown above.
- `profile`, `model`, `rounds`, `base_url`, `temperature`: actual local run settings.
- `post_votes`: a dictionary mapping each of `p1`, `p2`, `p3`, `p4` to its exact chosen option.

The importer rejects missing cases, altered packets, inconsistent seeds or transcripts, and mismatched settings.
It accepts the pinned runner's `metadata` and `runs` format, not legacy paper archives.
It checks the declared number of independent native duplications and requires at least one local game per case.
The two samples need not have equal sizes.
Do not count four ballots as four independent games.

Each `cases` row reports native and local game ballots, counts, post-vote accuracy and local-minus-native differences.
Native games are identified by their index in `runs` and their allocation seed.
Individual accuracy counts correct ballots.
Group accuracy follows the [published scorer](https://github.com/Yassellee/HiddenBench_ICML/blob/3be6ca16973e4fb751ffc0dfb7eb11f2d28335d1/src/hiddenbench/metrics.py): at least three of four ballots must be correct.
The simulator's `majority_vote` is a plurality choice and can name the right answer on a tie.
It is not the group accuracy.

This is a descriptive behaviour check, not a test of statistical equivalence.
Upstream shuffles packets and fact order, requests rationales and reminds speakers of their initial vote.
Its final vote prompt quotes the last discussion round in addition to the agent's own conversation history.
Do not pair `Person 1` with `p1`, or claim that equal scores establish identical behaviour.
