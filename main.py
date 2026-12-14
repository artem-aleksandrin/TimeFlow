import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from app.config import APP_VERSION, database_path
from app.database import Database
from app.ui.main_window import MainWindow
from app.ui.styles import STYLESHEET


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("TimeFlow")
    app.setApplicationVersion(APP_VERSION)
    app.setStyleSheet(STYLESHEET)
    try:
        db = Database(database_path())
        window = MainWindow(db)
        window.show()
        return app.exec()
    except Exception as exc:
        QMessageBox.critical(None, "Ошибка запуска TimeFlow", f"Не удалось запустить приложение:\n{exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
