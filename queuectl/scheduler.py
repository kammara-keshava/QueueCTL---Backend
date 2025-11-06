import sqlite3, subprocess, shlex, time
from typing import Optional
from .utils import now_ts
from .models import PENDING, RUNNING, SUCCEEDED, FAILED, DLQ, DEFAULT_BASE_DELAY, DEFAULT_MAX_DELAY, DEFAULT_MAX_RETRIES, DEFAULT_RUN_TIMEOUT

# ---------- Backoff ----------
def compute_backoff(base: float, attempts: int, cap: float) -> float:
    delay = base * (2 ** attempts)
    return delay if delay < cap else cap

# ---------- Claiming ----------
def claim_one_job(conn: sqlite3.Connection) -> Optional[sqlite3.Row]:
    
    # Safely claim a pending job by transitioning it to RUNNING inside a transaction.
    # Returns the job row AFTER update or None if no eligible job.
    
    now = now_ts()
    conn.execute("BEGIN IMMEDIATE")  # obtain a write lock; prevents double-claim across processes
    row = conn.execute(
        "SELECT id FROM jobs WHERE state=? AND next_run_at<=? ORDER BY created_at LIMIT 1",
        (PENDING, now)
    ).fetchone()
    if not row:
        conn.execute("COMMIT")
        return None

    job_id = row["id"]
    updated = conn.execute(
        "UPDATE jobs SET state=?, updated_at=? WHERE id=? AND state=?",
        (RUNNING, now, job_id, PENDING)
    )
    if updated.rowcount != 1:
        conn.execute("ROLLBACK")
        return None

    job = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    conn.execute("COMMIT")
    return job

# ---------- Execution ----------
def run_job(conn: sqlite3.Connection, job: sqlite3.Row):
    """
    Execute the command. Success = exit code 0.
    On failure, increment attempts and schedule with exponential backoff OR move to DLQ.
    """
    start = now_ts()
    try:
        # Use a shell to allow things like `sleep 2 && echo hi`
        completed = subprocess.run(job["command"], shell=True, capture_output=True, text=True, timeout=job["run_timeout"])
        ok = (completed.returncode == 0)
        err_text = "" if ok else (completed.stderr or completed.stdout or f"exit {completed.returncode}")
    except subprocess.TimeoutExpired as e:
        ok = False
        err_text = f"timeout after {job['run_timeout']}s"
    except Exception as e:
        ok = False
        err_text = f"exception: {e}"

    now = now_ts()
    attempts = int(job["attempts"])
    max_retries = int(job["max_retries"])

    if ok:
        with conn:
            conn.execute(
                "UPDATE jobs SET state=?, updated_at=?, last_error=NULL WHERE id=?",
                (SUCCEEDED, now, job["id"])
            )
        return

    # failure path: decide retry vs DLQ
    attempts += 1
    if attempts > max_retries:
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO dlq(id, command, attempts, max_retries, last_error, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                (job["id"], job["command"], attempts-1, max_retries, err_text, job["created_at"], now)
            )
            conn.execute("DELETE FROM jobs WHERE id=?", (job["id"],))
        return

    # retry with backoff
    base = float(get_conf(conn, "base_delay", DEFAULT_BASE_DELAY))
    cap  = float(get_conf(conn, "max_delay", DEFAULT_MAX_DELAY))
    delay = compute_backoff(base, attempts, cap)
    next_run = now + delay
    with conn:
        conn.execute(
            "UPDATE jobs SET state=?, attempts=?, next_run_at=?, last_error=?, updated_at=? WHERE id=?",
            (FAILED, attempts, next_run, err_text, now, job["id"])
        )

# ---------- Watchdog ----------
def reap_stuck_jobs(conn: sqlite3.Connection):
    """
    mark long-running jobs as FAILED and reschedule with backoff
    """
    now = now_ts()
    rows = conn.execute("SELECT * FROM jobs WHERE state=?", (RUNNING,)).fetchall()
    for job in rows:
        if now - float(job["updated_at"]) > float(job["run_timeout"]):
            attempts = int(job["attempts"]) + 1
            max_retries = int(job["max_retries"])
            if attempts > max_retries:
                with conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO dlq(id, command, attempts, max_retries, last_error, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                        (job["id"], job["command"], attempts-1, max_retries, "watchdog-timeout", job["created_at"], now)
                    )
                    conn.execute("DELETE FROM jobs WHERE id=?", (job["id"],))
            else:
                base = float(get_conf(conn, "base_delay", DEFAULT_BASE_DELAY))
                cap  = float(get_conf(conn, "max_delay", DEFAULT_MAX_DELAY))
                delay = compute_backoff(base, attempts, cap)
                with conn:
                    conn.execute(
                        "UPDATE jobs SET state=?, attempts=?, next_run_at=?, last_error=?, updated_at=? WHERE id=?",
                        (FAILED, attempts, now + delay, "watchdog-timeout", now, job["id"])
                    )

# ---------- Config helpers ----------
def get_conf(conn, key, default):
    row = conn.execute("SELECT value FROM config WHERE key=?", (key,)).fetchone()
    return float(row["value"]) if row else default
