# How RoboRunDiff compares robot evaluations

The first release targets a developer with two completed evaluations and a review decision. They need the location of the original record and the limits of the comparison. A change in outcome alone cannot identify a cause.

This decision merits a written contract because case identity crosses several readers, reports can outlive the producing version, and changing a key silently changes past results.

## Requirements and scale

| ID | Requirement | Acceptance evidence |
| --- | --- | --- |
| R1 | Read local structured episodes with a unique identity and a binary evaluator outcome. | JSON, JSONL, Parquet, malformed rows and the three [pinned projects](evidence.md) |
| R2 | Pair by identity, account for missing cases and reject ambiguous matches. | Shuffled rows, duplicates, disjoint runs and partial coverage tests |
| R3 | Separate task outcomes, final claims, conditions and a per-episode model-call limit. | Equal outcomes with changed claims, 115 matching configurations and a budget reversal |
| R4 | Give reviewers a local HTML view, a bounded PR summary and complete structured evidence. | Wheel install, offline demos, hostile strings, report discovery and CI exit tests |
| R5 | Keep CI policy explicit. Avoid silent replacement of earlier reviews. | Explicit check command, opt-in diff gates, coverage precedence and fresh output directory tests |

A local invocation reads two runs sequentially. The reference workload is 300 + 900 + 2,000 pairs across three separate comparisons. The 27 source files total about 191 MB on disk. RoboTwin accounts for about 188 MB and the two selectors each scan those shards. These are fixtures for sizing, not an input limit or a latency guarantee.

The default readers retain one index per side. For N input rows and M matched keys, indexing is expected O(N), sorting is O(M log M) plus sorting unmatched IDs, and memory grows with normalized records, report text and the largest decoded shard. Parquet projection avoids frames and videos. Each HTML report embeds all paired rows, although only 30 are listed per page. With one local operator there is no hosted service bill. Retaining two copies of the evidence in HTML and JSON dominates report storage. There is no background process, database or telemetry.

## Contract before implementation

`roborundiff check RUN` validates and indexes a single run. It reports absolute conflicts without inventing a baseline. It uses the same episode identities and input checks as paired review.

`roborundiff check BASELINE CANDIDATE` prints a short review without creating files. `--markdown` selects a job summary. The default checks cover regressions, new conflicts and claim loss. See the [glossary](../GLOSSARY.md). `--expect N` also rejects an unexpected pair count. `roborundiff diff BASELINE CANDIDATE --out NEW_DIR` saves all evidence with opt-in gates. A directory means its immediate supported files, sorted by filename. A prepared directory holds one run or one RoboTwin split. The [input contract](formats.md) defines the keys, optional evidence and source locations. A caller controls the direction. Different model labels are not evidence of chronological order.

The report producer writes UTF-8 files to a temporary sibling directory, then renames that directory into place. A single writer owns each destination. Existing destinations are rejected. A partial-coverage report is deliberately retained and the process exits 2. No common keys, malformed input, or ambiguous identity fail before writing. Conditions can affect interpretation without making identity ambiguous. They do not silently remove pairs or suppress CI gates.

### Evaluation plan v1

[Plans](audit.md) describe required coverage independently of results. `plan.py` validates TOML and checks artifact names without loading array payloads. `audit.py` applies the same rules to each run and compares findings by kind, subject and field. The explicit case list takes priority over observed sets. The reader exposes the raw episode only on the audit path. Unseeded LeRobot rows and validated success lists without episodes stay outside the pair index. They carry task-level coverage information only. A previously unavailable identity may be restored within that task, without inferring its prior outcome.

`schedule.py` expands explicit matrix parameters into the same case list used for a reviewed run. `adapters.py` feeds explicitly selected evidence to the canonical row validator. JSONL, LeRobot and Parquet detection remain unchanged. The CLI, assertion and Action consume one audit result.

`table.py` translates explicit CSV and JSONL columns into the same audit episodes. A group is part of identity. The audit relaxes unexpected-case checks only for whole new groups against a baseline without an exact list. It retains duplicate locations, checks coverage over distinct keys, and excludes ambiguous pairs from outcome comparison. Plan creation and ordinary comparisons still reject duplicates immediately. [Column mapping](tables.md) documents the contract.

`transitions.py` owns role-labelled scalar NPZ input for both audit and reconciliation. `reconcile.py` computes outcomes per suite and over the whole population. A role mismatch or duplicate ID invalidates the input. Different case sets block before aggregate comparison. This path has no policy regression threshold. See the [input contracts](native-audit.md). The JSON below documents `diff` reports. Audit counts, findings and exit policy have a [separate contract](audit.md#read-the-result).

### Replay snapshot v1

`record` indexes one run through the existing readers, then writes a new UTF-8 file exclusively. The versioned object stores selectors (`task` and `model`), a `needs_meta` flag and a map of case IDs to normalized facts. The `.rrd.json` suffix is reserved for companions and excluded from run directory scans. Source locations and human review notes are excluded from equality. The replay reader validates the schema and exact ID set before comparing types and values, including nulls. It shows the first 20 changed fields in case order. CLI and Action return 2 for invalid input and 1 for changes. The pytest plugin maps the same comparison to one test per file. The snapshot cannot supply a program to run or a path to open. The caller supplies the input, explicitly or by the companion filename.

### JSON contract v1

- `schema_version` is the integer 1. `labels` contains baseline then candidate. `demo` is present for curated examples.
- `only_baseline` and `only_candidate` are sorted ID lists. Each member of the intersection appears once in `pairs`. No imputation. An expected count can expose identical omissions. Verifying exact membership against a planned suite still requires an external manifest.
- A pair includes `case_id`, both normalized episodes with `source`, `flags` and `different_fields`. A source is a local locator. The caller retains the raw data, program version and configuration needed to reproduce an experiment.
- `summary` contains paired counts and per-side successes, explicit claims, conflicts and successes in the matching-condition subset. `same_conditions` counts nonempty equal condition maps without known pairing cautions. `unknown_conditions` counts pairs where both maps are empty. A key or type difference is reported. Absent metadata cannot establish equivalence.
- Since 0.2.1, `both_claims` counts pairs with explicit success or failure on both sides. `claim_coverage` stores the fractions `baseline`, `candidate` and `both` over `matched`. A side with zero explicit claims has zero recorded conflicts and no assessable claims. `claim_losses` counts losses per pair, independently of the net coverage change.
- For a call limit L, `budget` counts successful episodes with recorded calls ≤ L in the full intersection. `same_budget` uses the matching-condition subset. L is inclusive. Missing counts on any paired row invalidate this calculation.
- Since 0.3.0 each pair has a nullable `claim_loss_reason`. `summary.claim_loss_reasons` partitions all raw losses into `benchmark_success`, `context_cap`, `step_limit` and `unexplained`. `unexplained_claim_losses` counts the last group. [Integrity mode](workflows.md#claim-coverage) changes the check policy only.
- A side can carry `ended_by`, `initial_state` and `receipt` (missing or recovered). The flags `missing_receipt` and `recovered_receipt` identify affected pairs. Summary keys such as `candidate_recovered_receipts` and `baseline_missing_receipts` count each status per side. The optional metadata lookup precedes comparison. Recovery can change claims and their coverage, never task outcomes.
- Additional fields may appear within v1. Readers should ignore unfamiliar fields and reject unknown schema versions. A change to identity, outcome meaning or denominators requires a new version and fresh comparisons from raw runs. There is no automatic historical rewrite.

### Semantics reviewers can check

| Flag | Rule |
| --- | --- |
| `gain`, `regression` | Failure → success or success → failure |
| `new_conflict` | Candidate claims success despite failure and the baseline either succeeded or explicitly reported failure |
| `first_observed_conflict` | Candidate claims success despite failure and the baseline failed with absent, null or unknown claim |
| `claim_loss` | Explicit baseline claim becomes absent, null or unknown, regardless of outcome |
| `persistent_conflict`, `baseline_conflict` | Both sides conflict, or only the baseline conflicts |
| `conditions`, `caution` | Recorded fields differ, or the reader knows of a pairing limitation |
| `end_change` | Recorded end reasons differ, including a missing value on one side |
| `over_budget` | Candidate succeeded and exceeded the selected call limit |

In 0.2.0, `new_conflicts` included every candidate conflict outside the recorded baseline set. In 0.2.1 that set splits into `new_conflicts` and `first_observed_conflicts`. Add them to compare with old counts. A disappearing conflict can reflect missing evidence. Check for `claim_loss` alongside `baseline_conflict`. Counts measure recorded events. They cannot establish general self-assessment accuracy. Every gate evaluates all paired rows. Exit 2 takes priority over exit 1.

## Modules and data flow

```text
local files ─ read / native / parquet ─┐
                                       ├─ Episode ── compare.py ── review
selected facts ───────────── demo.py ──┘                            │
                                           cli.py ◀── summary ─────┤
                                              │                     ▼
                                         exit status            report.py
                                                               /    |    \
                                                           HTML    JSON   Markdown
```

- **Read** owns data-specific identity and schema validation. A new format must produce the same episode interface and evidence locators. Show a collision test and one real pair before adding a new adapter. [Experimental exports](workflows.md) stay outside automatic input detection until verified against real runs.
- **Compare** indexes, matches, flags and counts without I/O. There is one source of truth for finding semantics. The browser filters and displays results locally.
- **Report** orders findings for review and renders one shared result. Only the template is executable. JSON is embedded with less-than characters escaped. The browser uses text nodes for data. Markdown neutralizes table delimiters, inline HTML and backticks in user strings.
- **CLI** owns arguments, policy and exit codes. Internal Python functions are not versioned extension points.

### Alternatives and decision

| Option | Best fit | Trade-off here |
| --- | --- | --- |
| Per-project notebooks | New experimental metrics and ad hoc exploration | Each project would have to maintain its own pairing, artifact and exit rules |
| DuckDB for the entire comparison | Large out-of-core joins or analysts exploring many dimensions | Required installation for every demo and separate handling of nested tool receipts |
| In-memory Python with optional DuckDB reads | Small teams comparing local files in CI | Peak memory and browser payload grow with corpus size |

Use the third option for R1–R5. Standard-library JSON support keeps the default wheel small. [DuckDB's Python interface](https://duckdb.org/docs/current/clients/python/overview) is isolated in Parquet reads. Package data ships through [uv_build](https://docs.astral.sh/uv/concepts/build-backend/). If real runs exceed process memory, measure peak memory by shard before moving the index join to disk. If browser interaction slows first, split the evidence into paged files while keeping the summary contract stable.

## Risks and non-goals

| How the design could fail | Early signal | Response |
| --- | --- | --- |
| A key change merges unrelated scenarios | Duplicate IDs, sudden coverage drops, changed fixture counts | Refuse duplicates, keep one-sided keys, version changes and pin independent reference counts |
| Missing claims appear to improve reliability | Explicit-claim coverage drops as conflict counts fall | Preserve unknowns and check claim counts alongside outcome totals |
| A configuration change is mistaken for a policy gain | Full and matching-condition subsets move in different directions | Show both denominators, raw fields and cautions, review rerun selection manually |
| A report leaks private details | Filenames, prompts or task notes appear in the evidence | Run locally on trusted files, inspect and redact before sharing, keep generated outputs out of Git |

No model inference, simulator replay, autonomous robot control, root-cause assignment, statistical significance tests or automatic PR writes. Untrusted native database files and arbitrary remote URLs are outside the supported input model.

## Rollout and recovery

Start with demos, then the snapshot check, then one project in advisory mode. Enable a CI gate only when the owner agrees on identity, claim coverage and scope. For a release check, any single mismatch against the pinned expected counts in one complete run stops promotion. Disable gating, revert to the last verified wheel and rerun to a new directory. Existing reports are immutable evidence. Once an external consumer stores a new schema, keep its original reader or explicitly migrate that consumer. No source data is mutated.

## Open questions

Will maintainers use the comparison during a second real review? Do their logs expose a stable identity and an independent verdict? Measure onboarding from the first raw file to the first useful case, including mapping work. There is no adoption or five-minute onboarding claim yet.
