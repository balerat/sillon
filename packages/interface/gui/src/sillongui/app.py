"""`sillon-gui [path]`: open the project containing `path` (default: cwd)."""

import argparse
import logging
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from sillongui import preferences, theme
from sillongui.project import open_project
from sillongui.views.main_window import MainWindow

logger = logging.getLogger(__name__)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="sillon-gui", description="Browse a sillon project.")
    parser.add_argument("path", nargs="?", help="A path inside the project (default: cwd).")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    app = QApplication(sys.argv[:1])
    app.setApplicationName("sillon")
    theme.apply(app, preferences.current())

    try:
        project = open_project(args.path)
    except Exception as exc:
        logger.exception("Could not open project")
        QMessageBox.critical(None, "sillon", f"Could not open the project:\n\n{exc}")
        return 1

    logger.info("Project %s, database %s (read-only)", project.root, project.db_path)
    window = MainWindow(project)
    window.show()
    window.raise_()  # in front, not behind the terminal it was started from
    window.activateWindow()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
