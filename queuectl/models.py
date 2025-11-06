from dataclasses import dataclass
from typing import Optional
from datetime import datetime

PENDING = "pending"
RUNNING = "running"
SUCCEEDED = "succeeded"
FAILED = "failed"
DLQ = "dlq"

DEFAULT_BASE_DELAY = 2.0       # seconds
DEFAULT_MAX_DELAY = 60.0       # cap
DEFAULT_MAX_RETRIES = 3
DEFAULT_RUN_TIMEOUT = 120.0    # seconds
