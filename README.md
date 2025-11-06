# queuectl — Minimal Background Job Queue (Python)

`queuectl` is a CLI-based background job queue system that manages background tasks, retries failures using exponential backoff, and moves permanently failed jobs into a Dead Letter Queue (DLQ).  
State is persisted using SQLite to guarantee reliability across restarts.

---

## Features

| Capability | Supported |
|---|---|
| Enqueue jobs with shell commands | ✅ |
| Multiple worker processes | ✅ |
| Exponential backoff retries | ✅ |
| Dead Letter Queue (DLQ) | ✅ |
| Persistent storage across restarts | ✅ |
| Configuration (base delay, max delay etc.) | ✅ |
| Basic stats | ✅ |

---

## Tech Stack
- Python 3.9+
- SQLite (built-in)
- `click` for CLI

No external DB required — everything runs locally.

---

## Installation

```bash
git clone <your_repo_url>
cd queuectl
python3 -m venv .venv
source .venv/bin/activate
pip install -e .

```

## Initialize DB

```bash
queuectl init-db
```

## Usage Examples
### Enqueue jobs

```bash
queuectl enqueue --cmd "echo Hello"
queuectl enqueue --cmd "bash -c 'exit 1'" --max-retries 2
```

### Start workers

```bash
queuectl worker start --count 2

Note: press Ctrl+C to stop workers
```

## View jobs

```bash
queuectl list
queuectl list --state succeeded
queuectl list --state failed
queuectl dlq list
```

## Inspect stats

```bash
queuectl stats
```

## Retry failed jobs

```bash
queuectl retry --all
```

## Manage config


```bash
queuectl config set base_delay 2
queuectl config set max_delay 30
```


## How It Works


- Workers pick pending jobs in parallel.

- If a job fails, it is retried with exponential backoff.

- If max retries is reached → job is moved to DLQ.

- System stores everything in SQLite → survives restart.

## Output Image

![](output.png)


## Testing Instructions


1.Initialize DB
```bash
queuectl init-db
```
2.Enqueue a success + failure
```bash
queuectl enqueue --cmd "echo OK"
queuectl enqueue --cmd "bash -c 'exit 1'" --max-retries 2
```

3.Start workers
```bash
queuectl worker start --count 2
```

4.Observe state transitions
```bash
queuectl list --state succeeded
queuectl dlq list
```



## Notes / Trade-offs

- SQLite WAL mode minimizes lock contention for multiple workers.

- Jobs use shell commands, not Python functions, for portability.

- BEGIN IMMEDIATE transaction prevents double processing.