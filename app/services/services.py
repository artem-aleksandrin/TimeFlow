from __future__ import annotations

import csv
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Callable

from app.database.db import Database
from app.database.models import TimerSnapshot


def now_ts() -> int:
    return int(datetime.now().astimezone().timestamp())


def local_midnight(day: date) -> int:
    return int(datetime.combine(day, time.min).astimezone().timestamp())


def day_bounds(start: date, end: date) -> tuple[int, int]:
    if start > end:
        raise ValueError("Дата начала не может быть позже даты окончания")
    return local_midnight(start), local_midnight(end + timedelta(days=1))


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02}:{minutes:02}:{secs:02}"


class TaskService:
    def __init__(self, db: Database, clock: Callable[[], int] = now_ts):
        self.db, self.clock = db, clock

    def list(self, search: str = "", status: str | None = None, include_archived: bool = True) -> list[dict]:
        clauses, params = [], []
        if search.strip():
            clauses.append("title LIKE ?")
            params.append(f"%{search.strip()}%")
        if status:
            clauses.append("status = ?")
            params.append(status)
        elif not include_archived:
            clauses.append("status != 'archived'")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.db.connection() as c:
            rows = c.execute(f"SELECT * FROM tasks{where} ORDER BY updated_at DESC, id DESC", params).fetchall()
            return [dict(row) for row in rows]

    def get(self, task_id: int) -> dict:
        with self.db.connection() as c:
            row = c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            raise ValueError("Задача не найдена")
        return dict(row)

    def save(self, title: str, description: str = "", category: str = "", status: str = "planned", task_id: int | None = None) -> int:
        title = title.strip()
        if not title:
            raise ValueError("Введите название задачи")
        if status not in {"planned", "in_progress", "completed", "archived"}:
            raise ValueError("Некорректный статус задачи")
        now = self.clock()
        with self.db.connection() as c:
            if task_id:
                c.execute("UPDATE tasks SET title=?,description=?,category=?,status=?,updated_at=?,archived_at=? WHERE id=?",
                          (title, description.strip(), category.strip(), status, now, now if status == "archived" else None, task_id))
                if not c.execute("SELECT changes()").fetchone()[0]:
                    raise ValueError("Задача не найдена")
                return task_id
            cur = c.execute("INSERT INTO tasks(title,description,category,status,created_at,updated_at,archived_at) VALUES(?,?,?,?,?,?,?)",
                            (title, description.strip(), category.strip(), status, now, now, now if status == "archived" else None))
            return int(cur.lastrowid)

    def archive(self, task_id: int) -> None:
        with self.db.connection() as c:
            c.execute("UPDATE tasks SET status='archived',archived_at=?,updated_at=? WHERE id=?", (self.clock(), self.clock(), task_id))
            if not c.execute("SELECT changes()").fetchone()[0]:
                raise ValueError("Задача не найдена")

    def totals(self) -> dict[int, int]:
        with self.db.connection() as c:
            rows = c.execute("SELECT s.task_id, SUM(COALESCE(i.ended_at,?) - i.started_at) seconds FROM sessions s JOIN session_intervals i ON i.session_id=s.id WHERE s.task_id IS NOT NULL GROUP BY s.task_id", (self.clock(),)).fetchall()
        return {int(r[0]): int(r[1] or 0) for r in rows}


class TemplateService:
    def __init__(self, db: Database, clock: Callable[[], int] = now_ts):
        self.db, self.clock = db, clock

    def list(self) -> list[dict]:
        with self.db.connection() as c:
            return [dict(r) for r in c.execute("SELECT * FROM templates ORDER BY title COLLATE NOCASE").fetchall()]

    def save(self, title: str, description: str = "", category: str = "", template_id: int | None = None) -> int:
        title = title.strip()
        if not title:
            raise ValueError("Введите название шаблона")
        now = self.clock()
        with self.db.connection() as c:
            if template_id:
                c.execute("UPDATE templates SET title=?,description=?,category=?,updated_at=? WHERE id=?", (title, description.strip(), category.strip(), now, template_id))
                if not c.execute("SELECT changes()").fetchone()[0]:
                    raise ValueError("Шаблон не найден")
                return template_id
            cur = c.execute("INSERT INTO templates(title,description,category,created_at,updated_at) VALUES(?,?,?,?,?)", (title, description.strip(), category.strip(), now, now))
            return int(cur.lastrowid)

    def delete(self, template_id: int) -> None:
        with self.db.connection() as c:
            c.execute("DELETE FROM templates WHERE id=?", (template_id,))

    def create_task(self, template_id: int, tasks: TaskService) -> int:
        with self.db.connection() as c:
            row = c.execute("SELECT * FROM templates WHERE id=?", (template_id,)).fetchone()
        if not row:
            raise ValueError("Шаблон не найден")
        return tasks.save(row["title"], row["description"], row["category"])


class TimerService:
    def __init__(self, db: Database, clock: Callable[[], int] = now_ts):
        self.db, self.clock = db, clock
        self.active = self.restore()

    def restore(self) -> TimerSnapshot | None:
        with self.db.connection() as c:
            rows = c.execute("SELECT * FROM sessions WHERE status IN ('running','paused') ORDER BY id DESC").fetchall()
            if len(rows) > 1:
                raise RuntimeError("В базе найдено несколько незавершённых сессий")
            if not rows:
                return None
            s = rows[0]
            elapsed = c.execute("SELECT COALESCE(SUM(COALESCE(ended_at,?) - started_at),0) FROM session_intervals WHERE session_id=?", (self.clock(), s["id"])).fetchone()[0]
            return TimerSnapshot(s["id"], s["task_id"], s["task_name_snapshot"], s["status"], int(elapsed))

    def start(self, task_id: int) -> TimerSnapshot:
        with self.db.connection() as c:
            if c.execute("SELECT 1 FROM sessions WHERE status IN ('running','paused')").fetchone():
                raise ValueError("Уже есть незавершённая сессия")
            task = c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not task:
                raise ValueError("Выбранная задача не найдена")
            if task["status"] == "archived":
                raise ValueError("Нельзя начать архивную задачу")
            now = self.clock()
            cur = c.execute("INSERT INTO sessions(task_id,task_name_snapshot,started_at,status,created_at) VALUES(?,?,?,'running',?)", (task_id, task["title"], now, now))
            sid = int(cur.lastrowid)
            c.execute("INSERT INTO session_intervals(session_id,started_at) VALUES(?,?)", (sid, now))
            c.execute("UPDATE tasks SET status='in_progress',updated_at=? WHERE id=?", (now, task_id))
        self.active = self.restore()
        return self.active

    def _active_row(self, c):
        row = c.execute("SELECT * FROM sessions WHERE status IN ('running','paused')").fetchone()
        if not row:
            raise ValueError("Нет активной сессии")
        return row

    def pause(self) -> TimerSnapshot:
        with self.db.connection() as c:
            s = self._active_row(c)
            if s["status"] != "running":
                raise ValueError("Сессия уже приостановлена")
            c.execute("UPDATE session_intervals SET ended_at=? WHERE session_id=? AND ended_at IS NULL", (self.clock(), s["id"]))
            c.execute("UPDATE sessions SET status='paused' WHERE id=?", (s["id"],))
        self.active = self.restore()
        return self.active

    def resume(self) -> TimerSnapshot:
        with self.db.connection() as c:
            s = self._active_row(c)
            if s["status"] != "paused":
                raise ValueError("Сессия уже выполняется")
            c.execute("INSERT INTO session_intervals(session_id,started_at) VALUES(?,?)", (s["id"], self.clock()))
            c.execute("UPDATE sessions SET status='running' WHERE id=?", (s["id"],))
        self.active = self.restore()
        return self.active

    def finish(self) -> TimerSnapshot:
        with self.db.connection() as c:
            s = self._active_row(c)
            now = self.clock()
            if s["status"] == "running":
                c.execute("UPDATE session_intervals SET ended_at=? WHERE session_id=? AND ended_at IS NULL", (now, s["id"]))
            c.execute("UPDATE sessions SET status='completed',ended_at=? WHERE id=?", (now, s["id"]))
            if s["task_id"]:
                c.execute("UPDATE tasks SET status='completed',updated_at=? WHERE id=? AND status='in_progress'", (now, s["task_id"]))
        result = self.restore_by_id(s["id"])
        self.active = None
        return result

    def restore_by_id(self, sid: int) -> TimerSnapshot:
        with self.db.connection() as c:
            s = c.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
            elapsed = c.execute("SELECT COALESCE(SUM(COALESCE(ended_at,?) - started_at),0) FROM session_intervals WHERE session_id=?", (self.clock(), sid)).fetchone()[0]
        return TimerSnapshot(sid, s["task_id"], s["task_name_snapshot"], s["status"], int(elapsed))


class HistoryService:
    def __init__(self, db: Database, clock: Callable[[], int] = now_ts):
        self.db, self.clock = db, clock

    def sessions(self, start: date | None = None, end: date | None = None, task_id: int | None = None, completed_only: bool = True) -> list[dict]:
        clauses, params = [], []
        if completed_only:
            clauses.append("s.status='completed'")
        if start is not None and end is not None:
            lo, hi = day_bounds(start, end)
            clauses.extend(["i.started_at < ?", "COALESCE(i.ended_at,?) >= ?"])
            params += [hi, self.clock(), lo]
        if task_id:
            clauses.append("s.task_id=?")
            params.append(task_id)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.db.connection() as c:
            rows = c.execute("SELECT DISTINCT s.* FROM sessions s LEFT JOIN session_intervals i ON i.session_id=s.id" + where + " ORDER BY s.started_at DESC", params).fetchall()
            result = []
            for s in rows:
                intervals = c.execute("SELECT started_at,ended_at FROM session_intervals WHERE session_id=? ORDER BY started_at", (s["id"],)).fetchall()
                start_at = min((i["started_at"] for i in intervals), default=s["started_at"])
                end_at = max((i["ended_at"] if i["ended_at"] is not None else self.clock() for i in intervals), default=s["ended_at"] or self.clock())
                work = sum((i["ended_at"] if i["ended_at"] is not None else self.clock()) - i["started_at"] for i in intervals)
                result.append({**dict(s), "intervals": [dict(i) for i in intervals], "display_start": start_at, "display_end": end_at, "work_seconds": int(work), "pause_seconds": max(0, end_at-start_at-int(work))})
            return result

    def delete(self, session_id: int) -> None:
        with self.db.connection() as c:
            s = c.execute("SELECT status FROM sessions WHERE id=?", (session_id,)).fetchone()
            if not s:
                raise ValueError("Сессия не найдена")
            if s["status"] != "completed":
                raise ValueError("Нельзя удалить незавершённую сессию")
            c.execute("DELETE FROM sessions WHERE id=?", (session_id,))

    def daily_totals(self, start: date, end: date) -> dict[date, int]:
        lo, hi = day_bounds(start, end)
        totals = {start + timedelta(days=i): 0 for i in range((end-start).days+1)}
        with self.db.connection() as c:
            rows = c.execute("SELECT i.started_at, COALESCE(i.ended_at,?) ended_at FROM session_intervals i JOIN sessions s ON s.id=i.session_id WHERE s.status='completed' AND i.started_at < ? AND COALESCE(i.ended_at,?) > ?", (self.clock(), hi, self.clock(), lo)).fetchall()
        for r in rows:
            a, b = max(int(r["started_at"]), lo), min(int(r["ended_at"]), hi)
            while a < b:
                local_a = datetime.fromtimestamp(a).astimezone()
                next_day = local_a.date() + timedelta(days=1)
                boundary = min(b, local_midnight(next_day))
                totals[local_a.date()] = totals.get(local_a.date(), 0) + boundary-a
                a = boundary
        return totals


class StatisticsService:
    def __init__(self, history: HistoryService):
        self.history = history

    def summary(self, start: date, end: date) -> dict:
        totals = self.history.daily_totals(start, end)
        sessions = self.history.sessions(start, end)
        grouped: dict[str, int] = {}
        lo, hi = day_bounds(start, end)
        for s in sessions:
            clipped = sum(max(0, min(i["ended_at"] if i["ended_at"] is not None else self.history.clock(), hi) - max(i["started_at"], lo)) for i in s["intervals"])
            if clipped:
                grouped[s["task_name_snapshot"]] = grouped.get(s["task_name_snapshot"], 0) + clipped
        seconds = sum(totals.values())
        count = sum(1 for s in sessions if any(i["started_at"] < hi and (i["ended_at"] is None or i["ended_at"] > lo) for i in s["intervals"]))
        return {"total_seconds": seconds, "session_count": count, "average_seconds": seconds // count if count else 0, "by_task": grouped, "by_day": totals}


class ExportService:
    HEADERS = ["Название задачи", "Дата", "Начало", "Окончание", "Рабочее время", "Время пауз"]

    def __init__(self, history: HistoryService):
        self.history = history

    def export(self, path: str | Path, start: date, end: date) -> int:
        lo, hi = day_bounds(start, end)
        sessions = self.history.sessions(start, end)
        rows = []
        for s in sessions:
            by_day: dict[date, dict] = {}
            for interval in s["intervals"]:
                a = max(interval["started_at"], lo)
                b = min(interval["ended_at"] if interval["ended_at"] is not None else self.history.clock(), hi)
                if b <= a:
                    continue
                cursor = a
                while cursor < b:
                    dt = datetime.fromtimestamp(cursor).astimezone()
                    boundary = min(b, local_midnight(dt.date()+timedelta(days=1)))
                    day = by_day.setdefault(dt.date(), {"start": cursor, "end": boundary, "work": 0})
                    day["start"] = min(day["start"], cursor)
                    day["end"] = max(day["end"], boundary)
                    day["work"] += boundary-cursor
                    cursor = boundary
            for day, values in sorted(by_day.items()):
                rows.append([s["task_name_snapshot"], day.isoformat(), datetime.fromtimestamp(values["start"]).astimezone().strftime("%H:%M:%S"), datetime.fromtimestamp(values["end"]).astimezone().strftime("%H:%M:%S"), format_duration(values["work"]), format_duration(max(0, values["end"]-values["start"]-values["work"]))])
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(self.HEADERS)
            writer.writerows(rows)
        return len(rows)
