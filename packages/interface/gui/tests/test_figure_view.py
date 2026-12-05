import pytest
from PySide6.QtCore import Qt, QUrl
from sillongui_fixtures import open_window, private_settings, project_dir, runs, select_runs  # noqa: F401  (fixtures)

import sillongui.views.figure_view as figure_module
from sillongui.views.figure_view import FigureView, read_image


def _open_first_run(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0])
    view = window.figure_view
    qtbot.waitUntil(lambda: view.files.count() == 4, timeout=5000)
    return window, view


def _pick(qtbot, view, name):
    row = next(i for i in range(view.files.count()) if view.files.item(i).text() == name)
    view.files.setCurrentRow(row)


def test_a_png_is_decoded_off_the_gui_thread_and_shown_with_its_provenance(
    qtbot, project_dir, runs
):
    window, view = _open_first_run(qtbot, project_dir, runs)

    assert [view.files.item(i).text() for i in range(4)] == ["fit", "map", "report", "lost"]
    qtbot.waitUntil(lambda: view.stack.currentIndex() == FigureView.IMAGE, timeout=5000)
    assert not view.image.pixmap().isNull()
    assert view.caption.text() == "Linear fit of the curve"
    used = view.used.text()
    assert "href='lr'" in used and "href='score'" in used
    assert "not_logged" in used and "href='not_logged'" not in used  # not in this run


def test_svg_pdf_and_missing_files_each_get_their_own_display(qtbot, project_dir, runs):
    window, view = _open_first_run(qtbot, project_dir, runs)

    _pick(qtbot, view, "map")
    assert view.stack.currentIndex() == FigureView.SVG
    assert view.svg.renderer().isValid()
    assert view.svg.renderer().aspectRatioMode() == Qt.KeepAspectRatio  # not stretched
    assert "field" in view.used.text()  # `used` given as a plain string
    assert not view.caption.isVisibleTo(view)

    _pick(qtbot, view, "report")
    assert view.stack.currentIndex() == FigureView.MESSAGE
    assert "PDF" in view.message.text()
    assert view.open_button.isEnabled()

    _pick(qtbot, view, "lost")
    assert "not on disk" in view.message.text()
    assert not view.open_button.isEnabled()


def test_open_hands_the_file_to_the_default_app(qtbot, project_dir, runs, monkeypatch):
    opened = []
    monkeypatch.setattr(figure_module.QDesktopServices, "openUrl", opened.append)
    window, view = _open_first_run(qtbot, project_dir, runs)

    _pick(qtbot, view, "report")
    view.open_button.click()
    assert opened == [QUrl.fromLocalFile(str(view.current().path))]


def test_a_used_name_jumps_to_its_row(qtbot, project_dir, runs):
    window, view = _open_first_run(qtbot, project_dir, runs)

    view.used.linkActivated.emit("score")
    assert window.tabs.currentWidget() is window.results_view
    row = window.results_view.currentRow()
    assert window.results_view.item(row, 0).text() == "score"

    view.used.linkActivated.emit("lr")
    assert window.tabs.currentWidget() is window.params_view


def test_runs_without_figures_and_several_runs_say_so(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    view = window.figure_view

    select_runs(window, runs[1][0])
    qtbot.waitUntil(lambda: window.params_view.rowCount() == 1, timeout=5000)
    assert view.message.text() == "This run logged no figures."
    assert not view.footer.isVisibleTo(view)

    select_runs(window, runs[0][0], runs[2][0])
    assert view.files.count() == 0
    assert "2 runs selected" in view.message.text()


def test_an_undecodable_figure_is_reported_not_fatal(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    fit = next((project_dir / ".sillon" / "figure").rglob("fit.png"))
    fit.write_bytes(b"not a png")
    select_runs(window, runs[0][0])

    qtbot.waitUntil(lambda: "Could not decode" in window.figure_view.message.text(), timeout=5000)
    assert "Could not show figure fit" in window.output_view.log_view.toPlainText()


def test_read_image_refuses_files_over_the_limit(tmp_path, monkeypatch):
    big = tmp_path / "big.png"
    big.write_bytes(b"x" * 2000)
    monkeypatch.setattr(figure_module, "MAX_LOAD_BYTES", 1000)
    with pytest.raises(ValueError, match="display limit"):
        read_image(big)
