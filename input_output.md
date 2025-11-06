# input_output.md

This file demonstrates ONE full working example: enqueue + run workers + see output.
Every step is shown with command + expected output + inline comments.

---

## Example Scenario

We will enqueue 2 jobs:

* Job 1: works fine (`echo Hello`)
* Job 2: fails (`bash -c 'exit 1'`) and after retries goes to DLQ

---


## if .venv is not activated

```BASH
source .venv/bin/activate
```

### STEP 1 — Initialize database

```bash
queuectl init-db   # creates .queuectl.db with tables
```

### STEP 2 — Enqueue 2 jobs

```bash
queuectl enqueue --cmd "echo Hello"          # success job
queuectl enqueue --cmd "bash -c 'exit 1'" --max-retries 2  # failure job
```

output example:

```text
enqueued 55084d59-d0ce-4ef1-b79a-d102589d61af    # id auto-generated
enqueued e9f60c9c-f641-4a15-aab6-fd2a3bb502f0
```

line-by-line comments:

* `enqueue` inserts job into `jobs` table with state = `pending`
* `max-retries 2` means → try once → fail → retry twice → then DLQ

---

### STEP 3 — Start workers

```bash
queuectl worker start --count 2
```

*(press CTRL+C after few seconds)*

what happens internally:

* worker1 picks the echo job → immediately success
* worker2 picks exit 1 job → fails → scheduled again with backoff
* after retries exhausted → moved to DLQ

---

### STEP 4 — Verify results

```bash
queuectl list --state succeeded   # should show echo job id\queuectl dlq list                 # should show failed job id
```

sample output:

```text
# succeeded
55084d59-d0ce-4ef1-b79a-d102589d61af  attempts=0  cmd='echo Hello'

# dlq
id: e9f60c9c-f641-4a15-aab6-fd2a3bb502f0  attempts=2  err='exit 1'  cmd='bash -c 'exit 1''
```

comments:

* first job → `attempts=0` because it succeeded on first try
* second job → `attempts=2` because 2 retries were used and failed
* DLQ confirms failed terminal state

---

### Summary of Flow

```
pending --> running --> succeeded
pending --> running --> failed --> retry(backoff) --> failed --> retry(backoff) --> dlq
```
