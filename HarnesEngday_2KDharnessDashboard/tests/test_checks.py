"""Acceptance tests for the isolated dashboard checks suite."""

from app.checks import run_all_checks


def test_all_checks_pass_in_isolation():
    """Run all fifteen checks and require a fully green result."""
    result = run_all_checks()
    assert result["total"] == 15
    assert result["passed"] == 15
    assert result["failed"] == 0
    assert all(check["status"] == "pass" for check in result["checks"])
