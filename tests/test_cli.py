"""Tests for the CLI wrapper, with `plan_trip` replaced so no model is called."""

import io
import json

import pytest

from trip_agent import cli
from trip_agent.config import ConfigurationError
from trip_agent.models import AgentError, CannotPlan


@pytest.fixture
def requests_seen(monkeypatch):
    """Replace `plan_trip` with one that records requests and cannot plan."""
    seen = []

    def fake_plan_trip(request):
        seen.append(request)
        return CannotPlan(reason="missing_info", message="Nothing to go on.")

    monkeypatch.setattr(cli, "plan_trip", fake_plan_trip)
    return seen


def test_the_request_argument_is_planned_and_printed_as_json(requests_seen, capsys):
    exit_code = cli.main(["Cheap."])

    assert exit_code == cli.EXIT_OK
    assert requests_seen == ["Cheap."]
    assert json.loads(capsys.readouterr().out)["outcome"] == "cannot_plan"


def test_an_unquoted_request_is_joined_into_one(requests_seen):
    cli.main(["Beach", "week", "from", "JFK"])

    assert requests_seen == ["Beach week from JFK"]


def test_the_request_is_read_from_stdin_when_no_argument_is_given(
    requests_seen, monkeypatch
):
    monkeypatch.setattr("sys.stdin", io.StringIO("Tokyo for 8 days.\n"))

    cli.main([])

    assert requests_seen == ["Tokyo for 8 days.\n"]


def test_an_agent_error_is_printed_and_exits_non_zero(monkeypatch, capsys):
    monkeypatch.setattr(
        cli, "plan_trip", lambda request: AgentError(message="Model call failed.")
    )

    exit_code = cli.main(["Beach week."])

    assert exit_code == cli.EXIT_AGENT_ERROR
    assert json.loads(capsys.readouterr().out)["outcome"] == "agent_error"


def test_a_configuration_error_goes_to_stderr_with_its_own_exit_code(
    monkeypatch, capsys
):
    def raise_configuration_error(request):
        raise ConfigurationError("TRIP_AGENT_MODEL is not set.")

    monkeypatch.setattr(cli, "plan_trip", raise_configuration_error)

    exit_code = cli.main(["Beach week."])

    captured = capsys.readouterr()
    assert exit_code == cli.EXIT_CONFIGURATION_ERROR
    assert captured.out == ""
    assert "TRIP_AGENT_MODEL is not set." in captured.err
