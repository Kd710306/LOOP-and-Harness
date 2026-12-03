from eval.run_kpis import collect_kpis, main


def test_collect_kpis_returns_initial_counts() -> None:
    assert collect_kpis() == {"scenarios_run": 0, "exceptions_resolved": 0}


def test_main_succeeds(capsys) -> None:
    assert main() == 0
    assert capsys.readouterr().out == '{"exceptions_resolved": 0, "scenarios_run": 0}\n'
