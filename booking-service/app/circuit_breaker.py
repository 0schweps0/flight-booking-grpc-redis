import threading
import time
from enum import Enum


class CircuitState(str, Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 5, recovery_timeout: int = 15):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout

        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.last_failure_time = 0.0

        self._lock = threading.Lock()

    def before_request(self):
        with self._lock:
            if self.state == CircuitState.OPEN:
                now = time.time()
                if now - self.last_failure_time >= self.recovery_timeout:
                    self.state = CircuitState.HALF_OPEN
                    print("[CIRCUIT] OPEN -> HALF_OPEN", flush=True)
                else:
                    raise RuntimeError("Circuit breaker is OPEN")

    def record_success(self):
        with self._lock:
            if self.state in (CircuitState.HALF_OPEN, CircuitState.OPEN):
                print(f"[CIRCUIT] {self.state} -> CLOSED", flush=True)

            self.state = CircuitState.CLOSED
            self.failure_count = 0
            self.last_failure_time = 0.0

    def record_failure(self):
        with self._lock:
            self.failure_count += 1
            self.last_failure_time = time.time()

            if self.state == CircuitState.HALF_OPEN:
                self.state = CircuitState.OPEN
                print("[CIRCUIT] HALF_OPEN -> OPEN", flush=True)
                return

            if self.failure_count >= self.failure_threshold and self.state == CircuitState.CLOSED:
                self.state = CircuitState.OPEN
                print("[CIRCUIT] CLOSED -> OPEN", flush=True)