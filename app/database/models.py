from dataclasses import dataclass


@dataclass(frozen=True)
class TimerSnapshot:
    session_id: int
    task_id: int | None
    task_name: str
    status: str
    elapsed_seconds: int

