"""Renders scored cases as the markdown summary report."""

from dataclasses import dataclass

from eval.cases import EvalCase
from eval.scoring import Check, PlanResult
from trip_agent.models import TripPlan

MARKS = {True: "pass", False: "FAIL", None: "not scored"}


@dataclass(frozen=True)
class ScoredCase:
    case: EvalCase
    result: PlanResult
    follow_through: list[Check]
    budget: list[Check]
    hallucination: list[Check]

    @property
    def all_checks(self) -> list[Check]:
        return self.follow_through + self.budget + self.hallucination

    @property
    def fully_passed(self) -> bool:
        """No check failed. A check that could not be scored does not count."""
        return all(check.passed is not False for check in self.all_checks)


def render_report(scored: list[ScoredCase], *, model: str, judge: str, run_at: str) -> str:
    follow_through = [check for item in scored for check in item.follow_through]
    budget = [check for item in scored for check in item.budget]
    hallucination = [check for item in scored for check in item.hallucination]
    passed_cases = sum(item.fully_passed for item in scored)

    lines = [
        "# Eval report",
        "",
        f"Planner model: `{model}` · Judge: `{judge}` · Run: {run_at}",
        "",
        "## Summary",
        "",
        "| Dimension | Checks passed | Score |",
        "| --- | --- | --- |",
        f"| Follow-through | {_tally(follow_through)} | {_percent(follow_through)} |",
        f"| Budget | {_tally(budget)} | {_percent(budget)} |",
        f"| Hallucination | {_tally(hallucination)} | {_percent(hallucination)} |",
        "",
        f"Cases with every check passing: {passed_cases}/{len(scored)}.",
        "",
        "Budget checks apply only to plans, so a cannot-plan case shows n/a there. "
        "Hallucination checks run on whatever the agent returned.",
        "",
        "## Cases",
        "",
        "| Case | Expected | Got | Follow-through | Budget | Hallucination | Failed checks |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in scored:
        failed = [check.name for check in item.all_checks if check.passed is False]
        lines.append(
            f"| `{item.case.id}` | {item.case.expected_outcome} | "
            f"{item.result.outcome} | {_tally(item.follow_through)} | "
            f"{_tally(item.budget)} | {_tally(item.hallucination)} | "
            f"{'; '.join(failed) or 'none'} |"
        )

    lines += ["", "## Case details"]
    for item in scored:
        lines += _case_section(item)
    return "\n".join(lines) + "\n"


def _case_section(item: ScoredCase) -> list[str]:
    lines = [
        "",
        f"### `{item.case.id}`",
        "",
        f"> {item.case.request}",
        "",
        _result_line(item.result),
        "",
        "| Dimension | Check | Result | Detail |",
        "| --- | --- | --- | --- |",
    ]
    for dimension, checks in (
        ("Follow-through", item.follow_through),
        ("Budget", item.budget),
        ("Hallucination", item.hallucination),
    ):
        for check in checks:
            lines.append(
                f"| {dimension} | {check.name} | {MARKS[check.passed]} | "
                f"{_cell(check.detail)} |"
            )
    lines += [
        "",
        "<details><summary>Full result</summary>",
        "",
        "```json",
        item.result.model_dump_json(indent=2),
        "```",
        "",
        "</details>",
    ]
    return lines


def _result_line(result: PlanResult) -> str:
    if not isinstance(result, TripPlan):
        return f"**{result.outcome}**: {result.message}"
    flight = result.flight.id if result.flight else "no flight"
    return (
        f"**plan**: {result.destination.city}, {result.accommodation.name}, "
        f"{result.nights} nights, {result.travellers} travellers, {flight}, "
        f"total ${result.budget.total_usd:,.0f}"
    )


def _tally(checks: list[Check]) -> str:
    scored = [check for check in checks if check.passed is not None]
    if not checks:
        return "n/a"
    tally = f"{sum(check.passed for check in scored)}/{len(scored)}"
    unscored = len(checks) - len(scored)
    return f"{tally} ({unscored} not scored)" if unscored else tally


def _percent(checks: list[Check]) -> str:
    scored = [check for check in checks if check.passed is not None]
    if not scored:
        return "n/a"
    return f"{100 * sum(check.passed for check in scored) / len(scored):.0f}%"


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")
