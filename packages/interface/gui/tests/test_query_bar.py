from sillongui_fixtures import open_window, project_dir, runs  # noqa: F401  (fixtures)


def _shown(window):
    proxy = window.run_list.proxy
    return sorted(proxy.index(row, 0).data() for row in range(proxy.rowCount()))


def _query(qtbot, window, text):
    window.run_list.query_bar.set_text(text)
    qtbot.waitUntil(lambda: "Querying" not in window.run_list.query_bar.status.text(), timeout=5000)
    return _shown(window)


def test_parameter_queries_run_through_the_engine(qtbot, project_dir):
    window = open_window(qtbot, project_dir)
    # lr: first_run 0.1, second_run 0.2, third_run 0.05
    assert _query(qtbot, window, "lr=0.1") == ["first_run"]
    assert _query(qtbot, window, "lr<0.15") == ["first_run", "third_run"]
    assert _query(qtbot, window, "optimizer~AD") == ["first_run", "third_run"]
    assert "2 of 3 runs" in window.run_list.query_bar.status.text()


def test_fields_dates_presence_and_results(qtbot, project_dir):
    window = open_window(qtbot, project_dir)
    assert _query(qtbot, window, "status:failed") == ["second_run"]
    assert _query(qtbot, window, "after:2026-06-02") == ["second_run", "third_run"]
    assert _query(qtbot, window, "has:coef") == ["first_run", "third_run"]
    assert _query(qtbot, window, "result.score>0.26") == ["third_run"]  # read from the glob


def test_words_and_terms_combine(qtbot, project_dir):
    window = open_window(qtbot, project_dir)
    assert _query(qtbot, window, "third lr<0.15") == ["third_run"]
    assert _query(qtbot, window, "") == ["first_run", "second_run", "third_run"]
    assert not window.run_list.query_bar.status.isVisibleTo(window)


def test_a_bad_term_is_explained_and_changes_nothing(qtbot, project_dir):
    window = open_window(qtbot, project_dir)
    _query(qtbot, window, "lr=0.1")
    window.run_list.query_bar.set_text("lr>adam")
    assert "compares numbers" in window.run_list.query_bar.status.text()
    assert _shown(window) == ["first_run"]  # the last good query still applies


def test_an_answer_to_a_retyped_query_is_dropped(qtbot, project_dir):
    window = open_window(qtbot, project_dir)
    run_list = window.run_list
    _query(qtbot, window, "lr=0.1")
    stale = run_list._token - 1
    run_list.show_matches(stale, {"second_run"})
    assert _shown(window) == ["first_run"]


def test_completion_offers_the_project_names(qtbot, project_dir):
    window = open_window(qtbot, project_dir)
    bar = window.run_list.query_bar
    qtbot.waitUntil(lambda: bar.vocabulary != {}, timeout=5000)
    words = bar.completer.model().stringList()
    for word in ("lr", "param.optimizer", "result.score", "has:coef", "status:failed", "tag:"):
        assert word in words

    bar.edit.setText("status:failed res")
    bar.edit.setCursorPosition(len(bar.edit.text()))
    bar._complete("result.score")
    assert bar.edit.text() == "status:failed result.score"


def test_a_selected_run_filtered_out_leaves_the_details(qtbot, project_dir, runs):
    from sillongui_fixtures import select_runs

    window = open_window(qtbot, project_dir)
    select_runs(window, runs[1][0])  # second_run
    qtbot.waitUntil(lambda: window.params_view.rowCount() == 1, timeout=5000)
    _query(qtbot, window, "lr=0.1")
    assert window.run_list.selected_uuids() == []
    assert window.params_view.rowCount() == 0
