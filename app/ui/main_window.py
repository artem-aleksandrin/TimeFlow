from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QDate
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDateEdit, QFileDialog, QFrame, QHBoxLayout,
    QInputDialog, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
    QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QSplitter)

from app.database.models import TimerSnapshot
from app.services.services import ExportService, HistoryService, StatisticsService, TaskService, TemplateService, TimerService, format_duration
from app.ui.dialogs import TaskDialog


def qdate_date(d: QDate) -> date:
    return date(d.year(), d.month(), d.day())


class MainWindow(QMainWindow):
    def __init__(self, db):
        super().__init__()
        self.db = db
        self.tasks, self.templates = TaskService(db), TemplateService(db)
        self.timer = TimerService(db)
        self.history = HistoryService(db)
        self.stats = StatisticsService(self.history)
        self.exporter = ExportService(self.history)
        self.setWindowTitle("TimeFlow — учёт рабочего времени")
        self.setMinimumSize(1050, 680)
        root = QWidget(); outer = QHBoxLayout(root); outer.setContentsMargins(0, 0, 0, 0)
        side = QFrame(); side.setFixedWidth(225); side.setStyleSheet("background:white;border-right:1px solid #e6eaf1")
        sl = QVBoxLayout(side); brand = QLabel("◷  TimeFlow"); brand.setAlignment(Qt.AlignLeft | Qt.AlignVCenter); brand.setMinimumWidth(0); brand.setStyleSheet("font-size:18pt;font-weight:700;color:#365ee8;padding:10px 12px")
        sl.addWidget(brand)
        self.nav = QListWidget()
        for label in ["Главная", "Задачи", "Шаблоны", "История", "Статистика"]: self.nav.addItem(label)
        sl.addWidget(self.nav); footer = QLabel("Локальный учёт\nВерсия 1.0.0"); footer.setStyleSheet("color:#7a8497;padding:14px"); sl.addWidget(footer)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._dashboard())
        self.pages.addWidget(self._tasks_page())
        self.pages.addWidget(self._templates_page())
        self.pages.addWidget(self._history_page())
        self.pages.addWidget(self._statistics_page())
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.nav.setCurrentRow(0)
        outer.addWidget(side); outer.addWidget(self.pages, 1); self.setCentralWidget(root)
        self.tick = QTimer(self); self.tick.setInterval(500); self.tick.timeout.connect(self.refresh_timer); self.tick.start()
        self.refresh_all()

    def _page(self, title):
        w = QWidget(); l = QVBoxLayout(w); l.setContentsMargins(28, 24, 28, 24); l.setSpacing(16)
        h = QLabel(title); h.setStyleSheet("font-size:22pt;font-weight:700"); l.addWidget(h)
        return w, l

    def _card(self, layout):
        f = QFrame(); f.setObjectName("card"); f.setStyleSheet("QFrame#card{background:white;border:1px solid #e6eaf1;border-radius:14px}")
        layout.addWidget(f); return f

    def _dashboard(self):
        w,l=self._page("Главная")
        card=self._card(l); cl=QVBoxLayout(card); cl.setContentsMargins(22,18,22,18)
        self.active_title=QLabel("Выберите задачу для начала работы"); self.active_title.setStyleSheet("font-size:13pt;color:#596579"); cl.addWidget(self.active_title)
        self.timer_label=QLabel("00:00:00"); self.timer_label.setAlignment(Qt.AlignCenter); self.timer_label.setStyleSheet("font-size:42pt;font-weight:700;color:#233b89;padding:14px"); cl.addWidget(self.timer_label)
        bar=QHBoxLayout(); self.task_pick=QComboBox(); bar.addWidget(self.task_pick,1)
        self.start_btn=self._button("Старт",True,self.start_timer); self.pause_btn=self._button("Пауза",False,self.pause_timer); self.resume_btn=self._button("Продолжить",False,self.resume_timer); self.finish_btn=self._button("Завершить",False,self.finish_timer)
        for b in (self.start_btn,self.pause_btn,self.resume_btn,self.finish_btn): bar.addWidget(b)
        self.task_pick.currentIndexChanged.connect(lambda _: self.refresh_timer())
        cl.addLayout(bar)
        row=QHBoxLayout(); self.today_time=QLabel(); self.today_count=QLabel()
        for label in (self.today_time,self.today_count):
            f=QFrame(); f.setObjectName("card"); f.setStyleSheet("QFrame#card{background:white;border:1px solid #e6eaf1;border-radius:14px}"); x=QVBoxLayout(f); label.setStyleSheet("font-size:17pt;font-weight:600;padding:14px"); x.addWidget(label); row.addWidget(f)
        l.addLayout(row); l.addWidget(QLabel("Последние задачи")); self.recent=QListWidget(); l.addWidget(self.recent,1)
        return w

    def _button(self, text, primary, fn):
        b=QPushButton(text); b.setObjectName("primary" if primary else ""); b.clicked.connect(fn); return b

    def _tasks_page(self):
        w,l=self._page("Задачи"); bar=QHBoxLayout(); self.task_search=QComboBox(); self.task_search.setEditable(True); self.task_search.setPlaceholderText("Поиск по названию")
        self.task_status=QComboBox(); self.task_status.addItem("Все статусы",None)
        for text, val in [("Запланирована","planned"),("В работе","in_progress"),("Завершена","completed"),("В архиве","archived")]: self.task_status.addItem(text,val)
        bar.addWidget(self.task_search,1); bar.addWidget(self.task_status)
        bar.addWidget(self._button("＋ Новая задача",True,self.add_task)); bar.addWidget(self._button("Изменить",False,self.edit_task)); bar.addWidget(self._button("В архив",False,self.archive_task)); l.addLayout(bar)
        self.task_table=self._table(["Название","Категория","Статус","Всего времени"]); l.addWidget(self.task_table,1)
        self.task_search.currentTextChanged.connect(lambda _: self.refresh_tasks()); self.task_status.currentIndexChanged.connect(lambda _: self.refresh_tasks())
        return w

    def _templates_page(self):
        w,l=self._page("Шаблоны задач"); bar=QHBoxLayout(); bar.addWidget(self._button("＋ Новый шаблон",True,self.add_template)); bar.addWidget(self._button("Изменить",False,self.edit_template)); bar.addWidget(self._button("Создать задачу",False,self.task_from_template)); bar.addWidget(self._button("Удалить",False,self.delete_template)); l.addLayout(bar)
        self.template_table=self._table(["Название","Категория","Описание"]); l.addWidget(self.template_table,1); return w

    def _table(self, headers):
        t=QTableWidget(0,len(headers)); t.setHorizontalHeaderLabels(headers); t.setSelectionBehavior(QAbstractItemView.SelectRows); t.setSelectionMode(QAbstractItemView.SingleSelection); t.setEditTriggers(QAbstractItemView.NoEditTriggers); t.horizontalHeader().setStretchLastSection(True); t.verticalHeader().setVisible(False); return t

    def _history_page(self):
        w,l=self._page("История сессий"); bar=QHBoxLayout(); self.hist_start=QDateEdit(QDate.currentDate().addDays(-30)); self.hist_start.setCalendarPopup(True); self.hist_end=QDateEdit(QDate.currentDate()); self.hist_end.setCalendarPopup(True)
        self.hist_task=QComboBox(); self.hist_task.addItem("Все задачи",None); bar.addWidget(QLabel("С:")); bar.addWidget(self.hist_start); bar.addWidget(QLabel("по:")); bar.addWidget(self.hist_end); bar.addWidget(self.hist_task,1); bar.addWidget(self._button("Экспорт CSV",True,self.export_csv)); bar.addWidget(self._button("Удалить сессию",False,self.delete_session)); l.addLayout(bar)
        self.history_table=self._table(["Задача","Дата","Начало","Окончание","Рабочее время","Время пауз"]); l.addWidget(self.history_table,1); self.history_total=QLabel(); self.history_total.setStyleSheet("font-size:12pt;font-weight:600"); l.addWidget(self.history_total)
        self.hist_start.dateChanged.connect(lambda _: self.refresh_history()); self.hist_end.dateChanged.connect(lambda _: self.refresh_history()); self.hist_task.currentIndexChanged.connect(lambda _: self.refresh_history()); self.history_table.cellDoubleClicked.connect(self.show_session_details)
        return w

    def _statistics_page(self):
        w,l=self._page("Статистика"); bar=QHBoxLayout(); self.stat_range=QComboBox()
        for label,n in [("Сегодня",1),("Последние 7 дней",7),("Последние 30 дней",30)]: self.stat_range.addItem(label,n)
        bar.addWidget(QLabel("Период:")); bar.addWidget(self.stat_range); bar.addStretch(); l.addLayout(bar)
        cards=QHBoxLayout(); self.stat_total=QLabel(); self.stat_count=QLabel(); self.stat_average=QLabel()
        for lab in (self.stat_total,self.stat_count,self.stat_average):
            f=QFrame(); f.setObjectName("card"); x=QVBoxLayout(f); lab.setStyleSheet("font-size:17pt;font-weight:600;padding:18px"); x.addWidget(lab); cards.addWidget(f)
        l.addLayout(cards); self.chart_holder=QVBoxLayout(); l.addLayout(self.chart_holder,1); self.stat_range.currentIndexChanged.connect(lambda _: self.refresh_statistics()); return w

    def refresh_all(self):
        self.refresh_tasks(); self.refresh_templates(); self.refresh_history_filters(); self.refresh_history(); self.refresh_timer(); self.refresh_today(); self.refresh_statistics()

    def refresh_tasks(self):
        if not hasattr(self,"task_table"): return
        rows=self.tasks.list(self.task_search.currentText() if hasattr(self,"task_search") else "", self.task_status.currentData() if hasattr(self,"task_status") else None)
        totals=self.tasks.totals(); self.task_table.setRowCount(len(rows))
        labels={"planned":"Запланирована","in_progress":"В работе","completed":"Завершена","archived":"В архиве"}
        for i,r in enumerate(rows):
            for col,val in enumerate((r["title"],r["category"],labels[r["status"]],format_duration(totals.get(r["id"],0)))): self.task_table.setItem(i,col,QTableWidgetItem(str(val)))
            self.task_table.item(i,0).setData(Qt.UserRole,r["id"])
        if hasattr(self,"task_pick"):
            cur=self.task_pick.currentData(); self.task_pick.blockSignals(True); self.task_pick.clear()
            for r in self.tasks.list(include_archived=False): self.task_pick.addItem(r["title"],r["id"])
            idx=self.task_pick.findData(cur); self.task_pick.setCurrentIndex(idx if idx>=0 else 0); self.task_pick.blockSignals(False)

    def refresh_templates(self):
        if not hasattr(self,"template_table"): return
        rows=self.templates.list(); self.template_table.setRowCount(len(rows))
        for i,r in enumerate(rows):
            for j,k in enumerate(("title","category","description")): self.template_table.setItem(i,j,QTableWidgetItem(r[k]))
            self.template_table.item(i,0).setData(Qt.UserRole,r["id"])

    def refresh_history_filters(self):
        if not hasattr(self,"hist_task"): return
        cur=self.hist_task.currentData(); self.hist_task.blockSignals(True); self.hist_task.clear(); self.hist_task.addItem("Все задачи",None)
        for r in self.tasks.list(): self.hist_task.addItem(r["title"],r["id"])
        ix=self.hist_task.findData(cur); self.hist_task.setCurrentIndex(max(0,ix)); self.hist_task.blockSignals(False)

    def _selected_id(self, table):
        row=table.currentRow()
        return table.item(row,0).data(Qt.UserRole) if row>=0 and table.item(row,0) else None

    def _confirm(self, text):
        return QMessageBox.question(self,"Подтверждение",text,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes

    def _run(self, fn, refresh=True):
        try:
            value=fn()
            if refresh: self.refresh_all()
            return value
        except (ValueError, OSError, RuntimeError, sqlite3.Error) as e:
            QMessageBox.warning(self,"Не удалось выполнить действие",str(e)); return None

    def add_task(self):
        d=TaskDialog(self)
        if d.exec(): self._run(lambda:self.tasks.save(d.title.text(),d.description.toPlainText(),d.category.text(),d.status.currentData()))

    def edit_task(self):
        task_id=self._selected_id(self.task_table)
        if task_id is None: return QMessageBox.information(self,"Задачи","Сначала выберите задачу")
        item=self.tasks.get(task_id); d=TaskDialog(self,item)
        if d.exec(): self._run(lambda:self.tasks.save(d.title.text(),d.description.toPlainText(),d.category.text(),d.status.currentData(),task_id))

    def archive_task(self):
        task_id=self._selected_id(self.task_table)
        if task_id and self._confirm("Переместить выбранную задачу в архив?"): self._run(lambda:self.tasks.archive(task_id))

    def _template_dialog(self, item=None):
        d=TaskDialog(self,item,statuses=False)
        if d.exec(): return self._run(lambda:self.templates.save(d.title.text(),d.description.toPlainText(),d.category.text(),item["id"] if item else None))

    def add_template(self): self._template_dialog()
    def edit_template(self):
        tid=self._selected_id(self.template_table)
        item=next((x for x in self.templates.list() if x["id"]==tid),None)
        if item: self._template_dialog(item)
    def task_from_template(self):
        tid=self._selected_id(self.template_table)
        if tid: self._run(lambda:self.templates.create_task(tid,self.tasks))
    def delete_template(self):
        tid=self._selected_id(self.template_table)
        if tid and self._confirm("Удалить выбранный шаблон?"): self._run(lambda:self.templates.delete(tid))

    def _picked_task(self):
        if self.timer.active:
            selected=self.task_pick.currentData()
            if selected and selected!=self.timer.active.task_id and self._confirm("Сейчас уже есть незавершённая сессия. Завершить её и перейти к новой задаче?"):
                self._run(lambda:(self.timer.finish(),self.timer.start(selected)))
            return
        return self.task_pick.currentData()

    def start_timer(self):
        tid=self._picked_task()
        if tid and not self.timer.active: self._run(lambda:self.timer.start(tid))
    def pause_timer(self): self._run(self.timer.pause)
    def resume_timer(self): self._run(self.timer.resume)
    def finish_timer(self):
        if self._confirm("Завершить текущую рабочую сессию?"): self._run(self.timer.finish)

    def refresh_timer(self):
        s=self.timer.restore(); self.timer.active=s
        if s:
            self.active_title.setText(f"Текущая задача: {s.task_name}"); self.timer_label.setText(format_duration(s.elapsed_seconds))
            running=s.status=="running"; self.start_btn.setEnabled(self.task_pick.count()>0 and self.task_pick.currentData()!=s.task_id); self.pause_btn.setEnabled(running); self.resume_btn.setEnabled(not running); self.finish_btn.setEnabled(True)
        else:
            self.active_title.setText("Выберите задачу для начала работы"); self.timer_label.setText("00:00:00"); self.start_btn.setEnabled(self.task_pick.count()>0); self.pause_btn.setEnabled(False); self.resume_btn.setEnabled(False); self.finish_btn.setEnabled(False)

    def refresh_today(self):
        today=date.today(); sessions=self.history.sessions(today,today)
        total=self.history.daily_totals(today,today).get(today,0)
        self.today_time.setText(f"Сегодня\n{format_duration(total)}")
        self.today_count.setText(f"Сессий сегодня\n{sum(1 for s in sessions if datetime.fromtimestamp(s['display_start']).date()==today)}")
        self.recent.clear()
        totals=self.tasks.totals()
        for t in self.tasks.list(include_archived=False)[:5]: self.recent.addItem(QListWidgetItem(f"{t['title']}  ·  {format_duration(totals.get(t['id'],0))}"))

    def refresh_history(self):
        if not hasattr(self,"history_table"): return
        start,end=qdate_date(self.hist_start.date()),qdate_date(self.hist_end.date())
        if start>end: self.history_total.setText("Дата начала не может быть позже даты окончания"); return
        rows=self.history.sessions(start,end,self.hist_task.currentData()); self.history_table.setRowCount(len(rows))
        for i,s in enumerate(rows):
            a=datetime.fromtimestamp(s["display_start"]).astimezone(); b=datetime.fromtimestamp(s["display_end"]).astimezone()
            vals=(s["task_name_snapshot"],a.strftime("%d.%m.%Y"),a.strftime("%H:%M:%S"),b.strftime("%H:%M:%S"),format_duration(s["work_seconds"]),format_duration(s["pause_seconds"]))
            for j,val in enumerate(vals): self.history_table.setItem(i,j,QTableWidgetItem(val))
            self.history_table.item(i,0).setData(Qt.UserRole,s["id"])
        self.history_total.setText(f"Найдено сессий: {len(rows)}    Суммарное рабочее время: {format_duration(sum(s['work_seconds'] for s in rows))}")

    def show_session_details(self,row,col):
        sid=self._selected_id(self.history_table); s=next((x for x in self.history.sessions(completed_only=False) if x["id"]==sid),None)
        if s: QMessageBox.information(self,"Подробности сессии",f"{s['task_name_snapshot']}\nИнтервалов: {len(s['intervals'])}\nРабочее время: {format_duration(s['work_seconds'])}\nПаузы: {format_duration(s['pause_seconds'])}")

    def delete_session(self):
        sid=self._selected_id(self.history_table)
        if sid and self._confirm("Удалить выбранную сессию и её интервалы?"): self._run(lambda:self.history.delete(sid))

    def export_csv(self):
        start,end=qdate_date(self.hist_start.date()),qdate_date(self.hist_end.date())
        if start>end: return QMessageBox.warning(self,"Некорректный период","Дата начала не может быть позже даты окончания")
        name=f"TimeFlow_History_{start.isoformat()}_{end.isoformat()}.csv"
        path,_=QFileDialog.getSaveFileName(self,"Экспорт истории",str(Path.home()/"Documents"/name),"CSV (*.csv)")
        if path:
            result=self._run(lambda:self.exporter.export(path,start,end),False)
            if result is not None: QMessageBox.information(self,"Экспорт завершён",f"Сохранено строк: {result}\n{path}")

    def refresh_statistics(self):
        if not hasattr(self,"stat_range"): return
        end=date.today(); start=end-timedelta(days=int(self.stat_range.currentData() or 1)-1); data=self.stats.summary(start,end)
        self.stat_total.setText(f"Рабочее время\n{format_duration(data['total_seconds'])}"); self.stat_count.setText(f"Сессий\n{data['session_count']}"); self.stat_average.setText(f"В среднем за сессию\n{format_duration(data['average_seconds'])}")
        while self.chart_holder.count():
            item=self.chart_holder.takeAt(0)
            if item.widget(): item.widget().deleteLater()
        if not any(data["by_day"].values()):
            empty=QLabel("За выбранный период данных пока нет"); empty.setAlignment(Qt.AlignCenter); empty.setStyleSheet("color:#7a8497;font-size:12pt;padding:24px"); self.chart_holder.addWidget(empty); return
        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
            fig=Figure(figsize=(7,3),tight_layout=True); ax=fig.add_subplot(111)
            days=list(data["by_day"]); values=[data["by_day"][d]/3600 for d in days]
            ax.bar([d.strftime("%d.%m") for d in days],values,color="#5272ee"); ax.set_ylabel("Часы"); ax.grid(axis="y",alpha=.2); ax.set_axisbelow(True); ax.tick_params(axis="x",rotation=35)
            self.chart_holder.addWidget(FigureCanvasQTAgg(fig))
        except ImportError as e:
            label=QLabel(f"Не удалось загрузить график: {e}"); self.chart_holder.addWidget(label)
