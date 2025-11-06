import time, multiprocessing as mp, sqlite3
from .db import connect
from .scheduler import claim_one_job, run_job, reap_stuck_jobs
from .utils import now_ts

def worker_loop():
    conn = connect()
    idle = 0.1
    while True:
        job = claim_one_job(conn)
        if job:
            run_job(conn, job)
            idle = 0.0
        else:
            # no job: watchdog occasionally
            if int(now_ts()) % 5 == 0:
                reap_stuck_jobs(conn)
            time.sleep(0.2)

def start_pool(count: int):
    procs = []
    for _ in range(count):
        p = mp.Process(target=worker_loop, daemon=True)
        p.start()
        procs.append(p)
    try:
        for p in procs:
            p.join()
    except KeyboardInterrupt:
        # Graceful shutdown: allow child to finish current job and exit
        for p in procs:
            p.terminate()
