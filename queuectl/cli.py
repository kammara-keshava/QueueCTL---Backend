import click, sqlite3, uuid, time, json
from .db import init_db, connect, get_config, set_config
from .models import *
from .utils import now_ts
from .worker import start_pool

@click.group(help="queuectl - minimal background job queue")
def cli():
    pass

@cli.command("init-db", help="Initialize SQLite database")
def initdb():
    init_db()
    click.secho("Database initialized at .queuectl.db", fg="green")

@cli.command(help="Add a new job to the queue")
@click.option("--cmd", "command", required=True, help="Shell command to execute")
@click.option("--id", "id_", default=None, help="Custom job id (optional)")
@click.option("--max-retries", default=DEFAULT_MAX_RETRIES, show_default=True, type=int)
@click.option("--run-timeout", default=DEFAULT_RUN_TIMEOUT, show_default=True, type=float)
def enqueue(command, id_, max_retries, run_timeout):
    conn = connect()
    job_id = id_ or str(uuid.uuid4())
    now = now_ts()
    with conn:
        conn.execute(
            "INSERT INTO jobs(id,command,state,attempts,max_retries,next_run_at,run_timeout,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (job_id, command, PENDING, 0, max_retries, now, run_timeout, now, now)
        )
    click.secho(f"enqueued {job_id}", fg="green")

@cli.group(help="Worker pool controls")
def worker():
    pass

@worker.command("start")
@click.option("--count", default=2, show_default=True, type=int)
def worker_start(count):
    click.secho(f"Starting {count} worker(s)... (Ctrl+C to stop)", fg="yellow")
    start_pool(count)

@cli.command(help="List jobs by state")
@click.option("--state", type=click.Choice([PENDING, RUNNING, SUCCEEDED, FAILED]), default=None)
@click.option("--limit", default=50, show_default=True, type=int)
@click.option("--json", "as_json", is_flag=True, help="Output JSON")
def list(state, limit, as_json):
    conn = connect()
    if state:
        rows = conn.execute("SELECT * FROM jobs WHERE state=? ORDER BY created_at LIMIT ?", (state, limit)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM jobs ORDER BY created_at LIMIT ?", (limit,)).fetchall()
    if as_json:
        click.echo(json.dumps([dict(r) for r in rows], indent=2))
    else:
        for r in rows:
            click.echo(f"{r['id']}  {r['state']}  attempts={r['attempts']}  next={r['next_run_at']:.0f}  cmd='{r['command']}'")

@cli.group(help="Dead Letter Queue")
def dlq():
    pass

@dlq.command("list")
def dlq_list():
    conn = connect()
    rows = conn.execute("SELECT * FROM dlq ORDER BY updated_at DESC LIMIT 100").fetchall()
    for r in rows:
        click.echo(f"{r['id']}  attempts={r['attempts']}  err='{r['last_error']}'  cmd='{r['command']}'")

@cli.command(help="Retry failed jobs or a specific id")
@click.option("--id", "id_", default=None)
@click.option("--all", "retry_all", is_flag=True, help="Retry all FAILED jobs")
def retry(id_, retry_all):
    conn = connect()
    now = now_ts()
    if id_:
        with conn:
            conn.execute("UPDATE jobs SET state=?, next_run_at=?, updated_at=? WHERE id=?", (PENDING, now, now, id_))
        click.secho(f"job {id_} set to pending", fg="green")
    elif retry_all:
        with conn:
            conn.execute("UPDATE jobs SET state=?, next_run_at=?, updated_at=? WHERE state=?", (PENDING, now, now, FAILED))
        click.secho("all FAILED jobs set to pending", fg="green")
    else:
        click.secho("Use --id <job> or --all", fg="red")

@cli.group(help="Configuration (backoff, retries, timeouts)")
def config():
    pass

@config.command("get")
@click.argument("key")
def config_get(key):
    conn = connect()
    defaults = {
        "base_delay": str(DEFAULT_BASE_DELAY),
        "max_delay": str(DEFAULT_MAX_DELAY),
        "max_retries": str(DEFAULT_MAX_RETRIES),
        "run_timeout": str(DEFAULT_RUN_TIMEOUT),
    }
    val = get_config(conn, key, defaults.get(key, ""))
    click.echo(val)

@config.command("set")
@click.argument("key")
@click.argument("value")
def config_set(key, value):
    conn = connect()
    set_config(conn, key, value)
    click.secho(f"{key}={value}", fg="green")

@cli.command(help="Show summary stats")
def stats():
    conn = connect()
    def n(q, p=()):
        return conn.execute(q, p).fetchone()[0]
    click.echo(f"pending={n('SELECT COUNT(*) FROM jobs WHERE state=?', (PENDING,))} "
               f"running={n('SELECT COUNT(*) FROM jobs WHERE state=?', (RUNNING,))} "
               f"succeeded={n('SELECT COUNT(*) FROM jobs WHERE state=?', (SUCCEEDED,))} "
               f"failed={n('SELECT COUNT(*) FROM jobs WHERE state=?', (FAILED,))} "
               f"dlq={n('SELECT COUNT(*) FROM dlq')}")

if __name__ == "__main__":
    cli()
