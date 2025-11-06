# ARCHITECTURE.md — queuectl

`queuectl` is a minimal, production-minded background job queue implemented in Python. It exposes a CLI to enqueue shell commands, run multiple workers, retry failures with exponential backoff, and move permanently failed jobs into a Dead Letter Queue (DLQ). Job state persists in SQLite to survive restarts.

---

## 1) System Overview

**Processes**
- CLI: user interface to enqueue, configure, inspect.
- Workers (N processes): claim jobs, execute shell commands, update state.
- Watchdog (in each worker loop): reaps “stuck” running jobs that exceeded `run_timeout`.

**Storage**
- SQLite (WAL mode) single file `.queuectl.db`.

**Execution model**
- Workers poll for pending jobs, claim them transactionally, run the shell command, and transition to `succeeded`, `failed` (with backoff), or DLQ.

---

## 2) Data Model

```sql
jobs(
  id TEXT PK,
  command TEXT NOT NULL,
  state TEXT NOT NULL,
  attempts INTEGER NOT NULL,
  max_retries INTEGER NOT NULL,
  next_run_at REAL NOT NULL,
  run_timeout REAL NOT NULL,
  last_error TEXT,
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL
);

dlq(
  id TEXT PK,
  command TEXT NOT NULL,
  attempts INTEGER NOT NULL,
  max_retries INTEGER NOT NULL,
  last_error TEXT,
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL
);

config(key TEXT PK, value TEXT NOT NULL);
```

## 3) Job Lifecycle & State Machine

          +-----------+
      +---| pending   |<-------------------------------+
      |   +-----------+                                |
      |         | (claim, tx)                          | 
      |         v                                      |
      |   +-----------+                                |
      |   | running   |                                |
      |   +-----------+                                |
      |     |      \                                   |
      |     |ok      \ error/timeout                   |
      |     v          \                               |
      |  +-----------+  \                              |
      |  | succeeded |   \                             |
      |  +-----------+    \                            |
      |                    v                           |
      |              +-----------+  attempts < max     |
      |              |  failed   |---------------------+
      |              +-----------+  attempts >= max
      |                       |
      |                       v
      |                 +-----------+
      +-----------------|   dlq     |
                        +-----------+


## 4) Concurrency & Locking Strategy

Goal: prevent duplicate execution across multiple workers.

Technique: transactional claim with BEGIN IMMEDIATE.

Steps:

- begin transaction

- SELECT the oldest pending job where next_run_at <= now

- update that job → state=running IF it is still pending

- commit

If another worker tries same id it fails rowcount check.

WAL mode allows readers + 1 writer → smooth concurrency.

## 5) Execution Flow (Worker)

```bash
while True:
    job = claim_one_job()
    if not job:
        reap_stuck_running()
        sleep(200ms)
        continue

    run subprocess(command, timeout)
    if exitcode == 0:
        mark_succeeded()
    else:
        increment attempts + schedule with backoff OR move to DLQ
```

## 6) Retry & Exponential Backoff

Formula:

```bash
delay = min(base_delay * (2 ** attempts), max_delay)
```


## 7) Watchdog for Stuck Jobs

If a RUNNING job does not update for more than run_timeout seconds:

- If attempts remain → convert to FAILED and schedule delayed retry.

- If exhausted → move to DLQ.


## 8) CLI → System Mapping
| CLI Command    | Action                       |
| -------------- | ---------------------------- |
| enqueue        | insert new pending job       |
| worker start   | spawn N worker processes     |
| list           | show current job table       |
| dlq list       | show dlq table               |
| retry          | reset failed back to pending |
| config set/get | tweak backoff & timeouts     |
| stats          | summarize job counts         |


## 9) Idempotency & Safety Notes

- At-least-once delivery semantics.

- Commands executed via shell.

- Duplicate prevention handled by transactional claim.

## 10) Persistence & Restart

All state stored in SQLite.
Restart workers → everything resumes automatically.

## 11) Error Handling

Non-zero exit → retry logic.
Timeout → retry logic.
Exceptions → retry logic.

## 12) Performance Notes

- WAL improves write concurrency.

- Claims are short transactions.

- 200ms idle polling interval balances latency & CPU.

## 13) Configuration Model

config KV table supports:

| key         | default |
| ----------- | ------- |
| base_delay  | 2.0     |
| max_delay   | 60.0    |
| max_retries | 3       |
| run_timeout | 120.0   |


## 14) Known Limitations

- no job priorities

- no web UI

- no dedup key

- single queue only

## 15) Folder Layout

```BASH
queuectl/
  queuectl/
    cli.py
    db.py
    models.py
    scheduler.py
    worker.py
    utils.py
  README.md
  ARCHITECTURE.md
```