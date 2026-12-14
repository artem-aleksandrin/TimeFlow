import pytest

from app.database import Database
from app.services.services import HistoryService, TaskService, TemplateService, TimerService


@pytest.fixture
def clock():
    return {"now": 1_735_689_600}


@pytest.fixture
def services(tmp_path, clock):
    db = Database(tmp_path / "test.db")
    now = lambda: clock["now"]
    tasks = TaskService(db, now)
    templates = TemplateService(db, now)
    timer = TimerService(db, now)
    history = HistoryService(db, now)
    return db, tasks, templates, timer, history
