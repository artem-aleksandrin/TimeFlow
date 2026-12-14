from PySide6.QtWidgets import QDialog, QVBoxLayout, QFormLayout, QLineEdit, QTextEdit, QComboBox, QDialogButtonBox


class TaskDialog(QDialog):
    def __init__(self, parent=None, item=None, statuses=True):
        super().__init__(parent)
        self.setWindowTitle("Задача" if statuses else "Шаблон")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.title = QLineEdit(item["title"] if item else "")
        self.description = QTextEdit(item["description"] if item else "")
        self.description.setMaximumHeight(100)
        self.category = QLineEdit(item["category"] if item else "")
        form.addRow("Название *", self.title)
        form.addRow("Описание", self.description)
        form.addRow("Категория", self.category)
        self.status = QComboBox()
        self.status.addItem("Запланирована", "planned")
        self.status.addItem("В работе", "in_progress")
        self.status.addItem("Завершена", "completed")
        if statuses:
            form.addRow("Статус", self.status)
            if item:
                idx = self.status.findData(item["status"])
                self.status.setCurrentIndex(max(0, idx))
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

