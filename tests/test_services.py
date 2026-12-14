import datetime
import csv
import io
from datetime import date

import pytest

from app.services.services import ExportService, StatisticsService


def test_task_crud_archive_and_snapshot(services, clock):
    db, tasks, _, timer, history = services
    with pytest.raises(ValueError):
        tasks.save("  ")
    tid = tasks.save("  Отчёт  ", "Описание", "Работа")
    sid = timer.start(tid).session_id
    clock["now"] += 120
    timer.finish()
    tasks.save("Новое название", task_id=tid)
    tasks.archive(tid)
    assert timer.restore() is None
    assert history.sessions()[0]["task_name_snapshot"] == "Отчёт"
    with pytest.raises(ValueError):
        timer.start(tid)
    assert sid


def test_pause_resume_work_time_and_recovery(services, clock):
    db, tasks, _, timer, history = services
    tid = tasks.save("Работа")
    timer.start(tid)
    clock["now"] += 100
    timer.pause()
    clock["now"] += 500
    restored = type(timer)(db, lambda: clock["now"])
    assert restored.active.status == "paused"
    assert restored.active.elapsed_seconds == 100
    restored.resume()
    clock["now"] += 50
    restored.finish()
    row = history.sessions()[0]
    assert row["work_seconds"] == 150
    assert row["pause_seconds"] == 500


def test_running_session_restore_includes_closed_app_time(services, clock):
    db, tasks, _, timer, _ = services
    timer.start(tasks.save("Работа"))
    clock["now"] += 73
    assert type(timer)(db, lambda: clock["now"]).active.elapsed_seconds == 73


def test_only_one_active_session(services):
    _, tasks, _, timer, _ = services
    first, second = tasks.save("Первое"), tasks.save("Второе")
    timer.start(first)
    with pytest.raises(ValueError):
        timer.start(second)


def test_templates_create_independent_task(services):
    _, tasks, templates, _, _ = services
    template = templates.save("Шаблон", "Описание", "Категория")
    task = templates.create_task(template, tasks)
    templates.save("Переименован", template_id=template)
    assert tasks.get(task)["title"] == "Шаблон"
    templates.delete(template)
    assert templates.list() == []


def test_intervals_across_midnight_and_daily_statistics(services, clock):
    _, tasks, _, timer, history = services
    # 2025-01-01 23:59 UTC in Moscow; crossing midnight is deterministic in UTC.
    start = int(datetime.datetime(2025, 1, 1, 20, 59, tzinfo=datetime.timezone.utc).timestamp())
    clock["now"] = start
    timer.start(tasks.save("Ночная смена"))
    clock["now"] += 120
    timer.pause()
    timer.finish()
    daily = history.daily_totals(date(2025, 1, 1), date(2025, 1, 2))
    assert sum(daily.values()) == 120
    assert len([v for v in daily.values() if v]) == 2


def test_history_delete_recalculates_statistics(services, clock):
    _, tasks, _, timer, history = services
    timer.start(tasks.save("Работа")); clock["now"] += 30; timer.finish()
    stats = StatisticsService(history)
    today = datetime.date.fromtimestamp(clock["now"])
    before = stats.summary(today, today)["total_seconds"]
    row = history.sessions()[0]
    history.delete(row["id"])
    assert stats.summary(today, today)["total_seconds"] == before - 30


def test_csv_is_utf8_bom_semicolon_and_clips_period(services, clock, tmp_path):
    _, tasks, _, timer, history = services
    timer.start(tasks.save("Русская задача")); clock["now"] += 75; timer.finish()
    out = tmp_path / "history.csv"
    today = datetime.date.fromtimestamp(clock["now"])
    rows = ExportService(history).export(out, today, today)
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert b";" in raw and "Русская задача" in raw.decode("utf-8-sig")
    assert rows == 1
    parsed = list(csv.reader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";"))
    assert parsed[0] == ExportService.HEADERS
    assert parsed[1][4] == "00:01:15"


def test_statistics_match_history_and_csv_pause_duration(services, clock, tmp_path):
    _, tasks, _, timer, history = services
    timer.start(tasks.save("Сессия"))
    clock["now"] += 40
    timer.pause()
    clock["now"] += 90
    timer.resume()
    clock["now"] += 60
    timer.finish()
    row = history.sessions()[0]
    today = datetime.date.fromtimestamp(clock["now"])
    summary = StatisticsService(history).summary(today, today)
    assert summary["total_seconds"] == row["work_seconds"] == 100
    out = tmp_path / "pauses.csv"
    ExportService(history).export(out, today, today)
    parsed = list(csv.reader(io.StringIO(out.read_text(encoding="utf-8-sig")), delimiter=";"))
    assert parsed[1][5] == "00:01:30"


def test_invalid_date_range_rejected(services):
    _, _, _, _, history = services
    with pytest.raises(ValueError):
        history.daily_totals(date(2025, 2, 2), date(2025, 2, 1))
