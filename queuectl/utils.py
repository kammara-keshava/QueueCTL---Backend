from datetime import datetime, timezone

def now_ts() -> float:
    return datetime.now(tz=timezone.utc).timestamp()
