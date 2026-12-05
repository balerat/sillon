from PySide6.QtGui import QFont, QTextCharFormat
from sillongui_fixtures import (  # noqa: F401  (fixtures)
    HELPER,
    open_window,
    private_settings,
    project_dir,
    project_id,
    runs,
    select_runs,
    source,
)

from sillongui import theme
from sillongui.project import SourceFile
from sillongui.views.source_view import CodeView, SourceView
from sillongui.workers.task import TaskRunner


def _files(view) -> list:
    return [view.files.item(row).text() for row in range(view.files.count())]


def _wait_sources(qtbot, window, count):
    qtbot.waitUntil(lambda: window.source_view.files.count() == count, timeout=5000)


def test_the_entry_script_comes_first_then_the_users_modules(qtbot, project_dir, runs, source):
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0])
    _wait_sources(qtbot, window, 3)
    view = window.source_view

    assert _files(view) == ["run.py", "helpers.py", "lost.py"]
    assert not view.files.isHidden()
    assert view.code.toPlainText() == source  # the entry script is shown first

    view.files.setCurrentRow(1)
    assert view.code.toPlainText() == HELPER

    view.files.setCurrentRow(2)
    assert view.code.toPlainText() == ""
    assert "not in the project's source store" in view.code.placeholderText()


def test_a_run_without_a_code_version_shows_its_main_script_alone(qtbot, project_dir, runs, source):
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[2][0])  # main_source recorded, no code version
    _wait_sources(qtbot, window, 1)

    assert _files(window.source_view) == ["main script"]
    assert window.source_view.files.isHidden()  # nothing to choose between
    assert window.source_view.code.toPlainText() == source


def _format_at(view: CodeView, line: int, column: int):
    block = view.document().findBlockByNumber(line)
    formats = block.layout().formats()  # Qt frees this list's formats with it: copy out
    for span in formats:
        if span.start <= column < span.start + span.length:
            return QTextCharFormat(span.format)
    return None


def test_python_is_coloured_in_the_palette(qtbot):
    view = CodeView()
    qtbot.addWidget(view)
    view.set_code(HELPER)

    keyword = _format_at(view, 0, 0)  # `def`
    assert keyword.foreground().color() == theme.color("foam")
    assert keyword.fontWeight() == QFont.Bold
    assert _format_at(view, 3, 11).foreground().color() == theme.color("good")  # 42


def test_a_docstring_is_coloured_on_every_line_it_spans(qtbot):
    view = CodeView()
    qtbot.addWidget(view)
    view.set_code(HELPER)

    # Line 2 alone ("    lines.\"\"\"") looks like nothing; lexed whole, it is a docstring.
    second_line = _format_at(view, 2, 6)
    assert second_line is not None and second_line.fontItalic()


def test_windows_line_endings_keep_colours_aligned(qtbot):
    view = CodeView()
    qtbot.addWidget(view)
    view.set_code("x = 1\r\ny = 'two'\r\n")

    assert _format_at(view, 1, 4).foreground().color() == theme.color("ember")  # 'two'


def test_sources_reset_when_no_run_is_shown(qtbot):
    view = SourceView()
    qtbot.addWidget(view)
    view.set_sources([SourceFile("a.py", "a = 1\n", True), SourceFile("b.py", "b = 2\n", False)])
    view.set_sources([])

    assert view.files.count() == 0
    assert view.code.toPlainText() == ""
    assert "No source" in view.code.placeholderText()


def test_a_runner_forgets_a_task_once_it_reports(qtbot):
    runner = TaskRunner()
    results = []
    runner.run(lambda: 7, on_finished=results.append, on_failed=results.append)
    runner.run(lambda: 1 / 0, on_finished=results.append, on_failed=results.append)

    qtbot.waitUntil(lambda: len(results) == 2, timeout=5000)
    assert len(runner) == 0
    assert 7 in results and any("ZeroDivisionError" in str(r) for r in results)


def test_a_task_that_outlives_its_widget_is_dropped(qtbot):
    import shiboken6
    from PySide6.QtWidgets import QWidget

    from sillongui.workers.task import TaskRunner

    owner, delivered = QWidget(), []
    runner = TaskRunner(owner)
    runner.run(lambda: 1, on_finished=delivered.append, on_failed=delivered.append)
    shiboken6.delete(owner)

    qtbot.waitUntil(lambda: len(runner) == 0, timeout=5000)
    assert delivered == []


def test_an_entry_script_the_store_never_kept_comes_from_the_run(
    qtbot, project_dir, runs, source
):
    # Runs logged before the source store: the code version names the entry
    # script's hash, and only the run's own copy holds that text.
    from silloncommon.codeversion import source_hash
    from silloncommon.source_store import _path_for

    _path_for(project_dir / ".sillon", source_hash(source)).unlink()
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0])
    _wait_sources(qtbot, window, 3)

    assert _files(window.source_view)[0] == "run.py"
    assert window.source_view.code.toPlainText() == source
