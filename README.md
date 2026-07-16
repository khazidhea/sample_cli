# automation-cli

A batch provisioning client for **fakecloud**, a deliberately
unreliable simulated cloud API that ships in the same repo. The CLI
submits jobs, survives 500s, timeouts, 429s, lost replies, replayed
idempotency keys, `kill -9`, and double launches — and always tells
the truth about what happened, in its exit code and on disk.

The working spec is the scenario playbook in
[automation-cli-scenarios.html](https://khazidhea.github.io/sample_cli/automation-cli-scenarios.html)
(rendered via GitHub Pages; the source file lives in the repo root):
eighteen scripted scenarios (S1–S18), each converted into an
integration test under `tests/scenarios/`.

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Python 3.13 (uv will
fetch it).

```bash
uv sync
uv run pytest               # full suite, parallel via xdist, ~8s
uv run pytest -m "not subprocess"   # skip the real-process scenarios
uv run pytest -p no:xdist   # single process, e.g. for debugging
```

## Run

Start the fake cloud, then submit against it:

```bash
uv run fakecloud --port 8080 --seed 42
```

```bash
# a batch of jobs, one JSON object per line
uv run automation-cli submit --input tests/fixtures/jobs/instances.jsonl

# or one inline job
uv run automation-cli submit --name web-01 --type c5.large \
    --region eu-west-1 --image ubuntu-24.04

# re-running is always safe: succeeded rows are skipped locally
uv run automation-cli submit --input tests/fixtures/jobs/instances.jsonl

# read state back (pure local read; works while the service is down)
uv run automation-cli status                      # no selector: every operation
uv run automation-cli status web-01
uv run automation-cli status web-01 --history
uv run automation-cli status web-01 --verify      # one GET, reports drift
uv run automation-cli status --attention --fail-if-any   # cron/CI alarm

# finish what an interrupted or crashed run left behind
uv run automation-cli resume
```

Machine-readable JSON events go to stderr (`--log-file` redirects);
the command's result goes to stdout (`--output json` for scripts).
On a TTY the output is colorized for reading — the JSON underneath
is byte-identical to what a pipe receives, and `NO_COLOR=1` turns
paint off entirely. Every flag has a default — see `--help` on each
subcommand.

fakecloud's failure dials: `--fail-rate`, `--drop-after-create`,
`--fail-after-create` (seeded probabilities for soak testing),
`--rate-limit 5/s`, `--latency-ms`, and `--script faults.jsonl` for
surgical, per-name deterministic faults.

## Exit codes — the whole contract

| Code | Meaning |
|------|---------|
| 0 | every job succeeded or was safely skipped as a duplicate |
| 1 | at least one job failed terminally (or a read command found what it alarms on) |
| 2 | usage/config error — nothing was submitted, nothing was written |
| 3 | interrupted by signal — state saved, safe to `resume` |
| 4 | finished, but ≥1 job is stuck ambiguous — needs `resume` or a human |

Precedence in one run: `2 > 3 > 4 > 1 > 0`.

## How it works

One SQLite file (`--state-file`, WAL mode) is the CLI's whole
memory: `jobs` (current state, one row per operation), `events`
(append-only journal of every transition), `runs` (every
state-changing invocation, with heartbeat and pid), `meta` (schema
version + the endpoint the file was created against). Every status
change appends the journal event and updates the snapshot **in one
transaction** — the tests assert `fold(events) == jobs.status` and
`attempts == COUNT(attempt.started)` after every scenario.

The moves that make the hard scenarios work:

- **The idempotency key hits disk before the first byte leaves the
  machine**, and the row flips to `in_flight` before the request is
  sent. Kill the process at any instant; the next run knows a
  request may exist server-side.
- **Ambiguity is a first-class state.** A timeout or torn
  connection is written down as `ambiguous`, then resolved by
  asking (`GET` by key): found → succeeded without resubmit; 404 →
  retry, same key; can't ask → parked, exit 4. Never guessed.
- **Retries carry the same key**, so a 500-after-create is replayed
  by the server, not re-executed. Client dedup stops duplicate
  submissions; server key dedup stops duplicate executions.
- **429 obeys `Retry-After`** (a floor, never jittered down),
  pauses the whole pipeline, and halves the rate — AIMD, floored at
  1/s, creeping back on clean intervals.
- **Two processes on one state file split the work**: atomic claims
  (`UPDATE … WHERE status='pending'`), fenced writes, and a partial
  unique index (one live row per payload hash) that makes
  registration race-safe. Rows claimed elsewhere are watched to
  completion so each process's exit code covers its whole input.
- **Staleness is proven, not guessed**: a run is dead when it
  finalized, its pid is gone or recycled (`pid_start` check), or
  its heartbeat is older than `--stale-after`.

## Assumptions

- The state file lives on a local disk on one machine (SQLite does
  not coordinate over network filesystems); everything that touches
  it runs on that machine.
- A job's *name* is its logical identity: one name = one intended
  instance. One input file may not carry a name with two different
  payloads (rejected at validation); reusing a name for a genuinely
  different job across runs violates the input contract.
- Payload identity is the SHA-256 of the RFC 8785 (JCS) canonical
  form, NFC-normalized — formatting and unicode form don't change
  identity; an extra field does.
- The service's idempotency keys are durable and never expire, and
  `GET` by key is read-after-write consistent (fakecloud implements
  this contract).

## Failure scenarios handled

| Behavior | What the client does | Scenario tests |
|----------|----------------------|----------------|
| HTTP 500 | retry with backoff + jitter, same key | S8, S13 |
| Timeouts | mark ambiguous, reconcile by key, then act | S11, S18 |
| HTTP 429 | global pause per Retry-After, halve rate | S9 |
| Processed but reply lost | reconcile finds it; no resubmit, no duplicate | S12, S15 |
| Duplicate request ids | server replays the stored answer | S13, S16 |
| Unexpected disconnects | ambiguous, never blind-retried | S12, S15 |
| Service fully down | budget-bounded failure, retry.matched on re-run | S10 |
| Ctrl-C / SIGTERM | drain grace, flush, exit 3, resume continues | S14 |
| `kill -9` | WAL survives; stale rows reconciled on resume | S15 |
| Double launch | claims split the work, zero overlap | S16 |
| Reconcile channel also down | park, exit 4, name the next step | S18 |

## Trade-offs

- **`events` grows without bound.** Append-only forever *is* the
  audit guarantee; at this tool's scale that's the right trade.
  Compacting a years-old operator db would be an offline script,
  not a built feature.
- **Dedup is per state file.** Two hosts with separate state files
  would mint different keys and double-provision. Fixing that needs
  shared state or server-side payload dedup.
- **"500 is retryable" is a policy, not a law** — some 500s are
  forever. The retry budget caps the cost of guessing wrong.
- **Dedup skips are not journaled** — a job's `--history` shows its
  real lifecycle, not every re-run of a file over it. The audit
  trail for "someone re-ran this" is the `runs` row (full argv).
- **The adapted rate is not persisted** — it describes the
  service's mood, not our jobs. A fresh run starts at `--rate`.
- **Watched rows have a bounded patience** (120s), after which they
  count as unresolved rather than blocking forever. A watcher does
  not yet reclaim a run that dies mid-watch; a plain `resume` does.

## With another day

- A second-SIGINT hard-abort path through the drain (the state is
  already safe — the survivors just surface as stale `in_flight`).
- Reclaim-from-watch in S16: when the other process dies mid-job,
  the watcher should take the row over instead of waiting it out.
- `claim_epoch` in every write fence (fences are currently on
  `claimed_by_run`, which kills zombies; the epoch closes the
  theoretical same-run ABA).
- Schema migrations: `schema_version` is checked but there is only
  version 1; a migration runner is scaffolding away.
- Richer `--output json` for `submit` (per-job rows, not just
  counters), and a `--log-file` rotation note.
- Property-based tests (hypothesis) over the journal fold: random
  event sequences, assert snapshot/journal agreement.

## Development

Built test-first. The scenario playbook is the spec: each of the
eighteen scenarios became a failing integration test in
`tests/scenarios/` before the code that passes it existed, and
the unit tests around the tricky cores (journal fold, canonical
hashing, backoff, exit-code precedence) were written the same
way. The quality gate, all green before a commit:

```bash
uv run ruff check src tests
uv run flake8 src tests     # wemake-python-styleguide
uv run ty check src
uv run pytest
```

What each stage catches:

- **ruff** — the fast pass: real defects (undefined names, unused
  imports), bugbear footguns (mutable default arguments,
  late-binding closures), import order, comprehension misuse,
  `async` mistakes, and pre-3.13 idioms.
- **flake8 + wemake-python-styleguide** — the strictest linter in
  the Python world. Beyond naming and anti-pattern checks (no
  magic numbers, no vague names like `data` or `val`), its value
  here is hard budgets, tuned in [setup.cfg](setup.cfg):
  - **Length** — lines ≤ 120 chars; `try` bodies ≤ 5 lines, so
    it's obvious which line the `except` is actually guarding;
    names ≤ 60 chars.
  - **Complexity** — cyclomatic complexity ≤ 6 per function (at
    most six independent paths through it); cognitive score
    ≤ 11, which unlike cyclomatic charges extra for *nesting* —
    a flat chain of guard clauses stays cheap, an `if` inside a
    loop inside an `if` does not.
  - **Size** — per function, ≤ 9 local variables and ≤ 5 repeats
    of the same expression (past that, extract a variable); ≤ 4
    methods per class; ≤ 20 top-level members and ≤ 13 imports
    per module, so a module stays one idea.

  When a limit trips, the fix is decomposition — split the
  function, extract a module — not a `# noqa`. The exceptions
  that survived review are pinned per file in
  `per-file-ignores`, never disabled globally.
- **ty** — static type checking over `src`.
- **pytest** — the 166-test suite: unit tests plus one
  integration test per playbook scenario.

Coverage via pytest-cov:

```bash
uv run pytest --cov=src/automation_cli --cov=src/fakecloud
```

92% line coverage as of this commit. Read the misses knowing how
the suite runs: the `subprocess` scenarios (Ctrl-C, `kill -9`,
double launch) exercise `engine/pool.py`, `engine/watch.py`,
`engine/drain.py`, and `fakecloud/cli.py` in real child
processes that coverage does not trace, so those files read
lower than they are actually tested.

Layout: `src/automation_cli/` (the deliverable),
`src/fakecloud/` (the misbehaving service), `tests/unit/`,
`tests/fakecloud/`, `tests/scenarios/` (one file per playbook
scenario). Time in tests is scaled, not faked: every duration flag
accepts sub-second values (`--timeout 300ms`, `--backoff-base 5ms`),
so the whole suite replays eighteen disaster scenarios in seconds.
Tests run in parallel (pytest-xdist, work-stealing) — every test
gets its own tmp state file and an OS-assigned server port, so
workers never share anything.
