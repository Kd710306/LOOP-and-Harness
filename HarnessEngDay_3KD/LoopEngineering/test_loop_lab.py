from loop_lab import _checks, define_tasks, run_task


def test_loop_checks_pass():
    assert all(passed for _, passed in _checks())


def test_repairs_are_limited_to_two():
    result = run_task(define_tasks()[7], repairs=99)

    assert result.repairs_tried == 2
    assert result.reason == "verify_failed"


def test_failure_streak_brake_stops_wandering_task():
    result = run_task(define_tasks()[12], streak=3)

    assert result.reason == "streak"
    assert result.iterations == 3
