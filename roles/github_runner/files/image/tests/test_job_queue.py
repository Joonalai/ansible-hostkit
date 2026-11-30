import datetime as dt
import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import override

import job_finish
import job_queue
import pytest

BOT = "77"
ME = "5"
NOW = dt.datetime(2026, 11, 16, 12, 0, tzinfo=dt.UTC).timestamp()


def ago(minutes: float) -> str:
    """A GitHub time the given minutes before NOW."""
    return dt.datetime.fromtimestamp(NOW - minutes * 60, dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def pr(
    number: int, status: str = "working", *, draft: bool = True, issue: int = 0, opened: float = 60,
    updated: float = 5, user: str = BOT, labels: Iterable[str] = (),
) -> dict[str, object]:
    """One open PR as the queue's jq gives it."""
    first = f"Closes #{issue or number + 100}"
    return {
        "number": number, "draft": draft, "body": f"{first}\n\nLevel: claude:full · Status: {status}",
        "created_at": ago(opened), "updated_at": ago(updated), "user": user, "labels": list(labels),
    }


class Gh(list[tuple[str, ...]]):
    """A recorded gh over a repository's PRs, issues, comments and events."""

    def __init__(
        self,
        prs: Iterable[dict[str, object]] = (),
        recent: Iterable[tuple[int, Iterable[str]]] = (),
        queued: Iterable[tuple[int, Iterable[str], float]] = (),
        comments: Mapping[int, Sequence[tuple[str, object, float]]] | None = None,
        finish: dict[int, str] | None = None,
    ) -> None:
        super().__init__()
        self.finish = finish or {}
        self.prs = list(prs)
        self.recent = [(number, list(labels)) for number, labels in recent]
        self.queued = [(number, list(labels), minutes) for number, labels, minutes in queued]
        self.comments = comments or {}

    def __call__(self, *argv: str) -> str:  # noqa: PLR0911  (a fake that answers each call)
        self.append(argv)
        if argv[0] == "claude-job-finish":
            return self.finish.get(int(argv[2]), "continued")
        path = argv[2] if argv[2] != "--method" else argv[4]
        if "-f" in argv or "DELETE" in argv:
            return ""
        if path.endswith("/issues?state=open&per_page=100"):
            return ""
        if path.endswith("/comments?per_page=100"):
            return ""
        if "/pulls?" in path:
            return "\n".join(json.dumps(each) for each in self.prs)
        if "issues?" in path:
            listed = self.recent if "since=" in path else [(n, labels) for n, labels, _ in self.queued]
            return "\n".join(json.dumps({"number": n, "labels": labels}) for n, labels in listed)
        number = int(path.split("/")[4])
        if path.endswith("/events"):
            return "\n".join(ago(minutes) for n, _, minutes in self.queued if n == number)
        if path.endswith("/comments"):
            return "\n".join(
                json.dumps([user, marked is True, ago(minutes), marked == "cost"])
                for user, marked, minutes in self.comments.get(number, ())
            )
        return ""

    def posted(self) -> dict[int, str]:
        """The comments made, by the issue or PR they went on."""
        made = [call for call in self if "-f" in call and call[2].endswith("/comments")]
        return {int(call[2].split("/")[4]): call[-1].removeprefix("body=") for call in made}

    def continued(self) -> list[int]:
        return [int(call[2]) for call in self if call[:2] == ("claude-job-finish", "go-on")]

    def labelled(self) -> list[tuple[str, ...]]:
        return [call for call in self if call[2].endswith("/labels") and "-f" in call]

    def unlabelled(self) -> list[str]:
        return [call[4] for call in self if "DELETE" in call]


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    return {
        "GITHUB_REPOSITORY": "o/r",
        "CLAUDE_APP_BOT_ID": BOT,
        "CLAUDE_ALLOWED_IDS": f"[{ME}]",
        "CLAUDE_WORK_RUNNERS": "2",
        "CLAUDE_PRIORITY_LABELS": "",
        "GITHUB_OUTPUT": str(tmp_path / "output"),
        "GITHUB_EVENT_PATH": str(tmp_path / "event.json"),
        "GITHUB_EVENT_NAME": "issues",
    }


def labelled(env: dict[str, str], number: int = 9, label: str = "claude:full") -> dict[str, str]:
    """The environment of a job started by labelling an issue."""
    event = {"action": "labeled", "label": {"name": label}, "issue": {"number": number, "labels": [{"name": label}]}}
    Path(env["GITHUB_EVENT_PATH"]).write_text(json.dumps(event))
    return env


def output(env: dict[str, str]) -> str:
    path = Path(env["GITHUB_OUTPUT"])
    return path.read_text() if path.exists() else ""


# gate


def test_gate_passes_under_the_cap(env: dict[str, str]) -> None:
    gh = Gh(prs=[pr(1)])

    assert job_queue.main(["", "gate"], labelled(env), run=gh, now=NOW) == 0

    assert output(env) == ""
    assert gh.labelled() == []


def test_gate_at_the_cap_labels_the_issue_and_holds_the_job(env: dict[str, str]) -> None:
    gh = Gh(prs=[pr(1), pr(2)])

    assert job_queue.main(["", "gate"], labelled(env), run=gh, now=NOW) == 0

    assert output(env) == "queued=true\n"
    assert gh.labelled() == [("gh", "api", "repos/o/r/issues/9/labels", "-f", "labels[]=claude:queued")]


def test_gate_counts_an_issue_just_started_but_not_its_own(env: dict[str, str]) -> None:
    gh = Gh(prs=[pr(1)], recent=[(9, ["claude:full"]), (8, ["claude:review"])])

    job_queue.main(["", "gate"], labelled(env), run=gh, now=NOW)

    assert output(env) == "queued=true\n"


def test_gate_passes_a_comment_at_the_cap(env: dict[str, str]) -> None:
    env["GITHUB_EVENT_NAME"] = "issue_comment"
    gh = Gh(prs=[pr(1), pr(2)])

    job_queue.main(["", "gate"], labelled(env), run=gh, now=NOW)

    assert output(env) == ""
    assert gh == []


def test_gate_passes_an_issue_with_an_open_pr(env: dict[str, str]) -> None:
    gh = Gh(prs=[pr(1, issue=9), pr(2)])

    job_queue.main(["", "gate"], labelled(env), run=gh, now=NOW)

    assert output(env) == ""


def test_gate_passes_a_plan(env: dict[str, str]) -> None:
    gh = Gh(prs=[pr(1), pr(2)])

    job_queue.main(["", "gate"], labelled(env, label="claude:plan"), run=gh, now=NOW)

    assert output(env) == ""


@pytest.mark.parametrize("runners", ["", "0"])
def test_gate_does_nothing_without_a_cap(env: dict[str, str], runners: str) -> None:
    env["CLAUDE_WORK_RUNNERS"] = runners
    gh = Gh(prs=[pr(1), pr(2)])

    job_queue.main(["", "gate"], labelled(env), run=gh, now=NOW)

    assert output(env) == ""
    assert gh == []


def test_gate_does_not_count_asked_done_or_ready_prs_nor_other_authors(env: dict[str, str]) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "1"
    gh = Gh(prs=[
        pr(1, "asked: which way"), pr(2, "stopped: out of turns", draft=False), pr(3, draft=False), pr(4, user="6"),
        pr(5, "done"),
    ])

    job_queue.main(["", "gate"], labelled(env), run=gh, now=NOW)

    assert output(env) == ""


def test_gate_counts_a_draft_waiting_for_the_usage_limit_whatever_its_age(env: dict[str, str]) -> None:
    gh = Gh(prs=[pr(1), pr(2, updated=600, labels=["claude:waiting"])])

    job_queue.main(["", "gate"], labelled(env), run=gh, now=NOW)

    assert output(env) == "queued=true\n"


def test_gate_lets_the_job_run_when_it_cannot_read(env: dict[str, str]) -> None:
    def broken(*argv: str) -> str:
        raise job_queue.subprocess.CalledProcessError(1, argv)

    assert job_queue.main(["", "gate"], labelled(env), run=broken, now=NOW) == 0
    assert output(env) == ""


# next


def test_next_does_nothing_at_the_cap(env: dict[str, str]) -> None:
    gh = Gh(prs=[pr(1), pr(2), pr(3, "stopped: out of turns")], queued=[(9, [], 10)])

    assert job_queue.main(["", "next"], env, run=gh, now=NOW) == 0

    assert gh.posted() == {}
    assert gh.unlabelled() == []


def test_next_continues_the_oldest_stopped_draft_before_a_queued_issue(env: dict[str, str]) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "1"
    gh = Gh(
        prs=[pr(3, "stopped: out of turns", opened=30), pr(4, "stopped: out of context", opened=90)],
        queued=[(9, [], 10)],
    )

    job_queue.main(["", "next"], env, run=gh, now=NOW)

    assert gh.continued() == [4]
    assert gh.posted() == {}
    assert gh.unlabelled() == []


def test_next_continues_a_working_draft_whose_job_died(env: dict[str, str]) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "1"
    gh = Gh(prs=[pr(3, updated=job_queue.STALE_MINUTES + 1)], queued=[(9, [], 10)])

    job_queue.main(["", "next"], env, run=gh, now=NOW)

    assert ("claude-job-finish", "go-on", "3", "Its job ended with the host") in gh
    assert gh.unlabelled() == []


def test_next_takes_queued_issues_by_priority_then_by_when_they_were_queued(env: dict[str, str]) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "1"
    env["CLAUDE_PRIORITY_LABELS"] = "urgent, soon"
    gh = Gh(queued=[(7, [], 300), (8, ["soon"], 20), (9, ["soon", "bug"], 40), (6, ["later"], 500)])

    job_queue.main(["", "next"], env, run=gh, now=NOW)

    assert gh.unlabelled() == ["repos/o/r/issues/9/labels/claude:queued"]
    assert gh.posted()[9].startswith("@claude continue\n\n<!-- claude:auto-queue -->")


def test_next_takes_an_unprioritised_queue_in_the_order_it_was_queued(env: dict[str, str]) -> None:
    gh = Gh(queued=[(7, [], 30), (8, [], 300), (9, [], 3)])

    job_queue.main(["", "next"], env, run=gh, now=NOW)

    assert list(gh.posted()) == [8, 7]


def test_next_fills_two_places_in_one_run(env: dict[str, str]) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "3"
    gh = Gh(prs=[pr(1), pr(3, "stopped: out of turns")], queued=[(9, [], 10), (8, [], 5)])

    job_queue.main(["", "next"], env, run=gh, now=NOW)

    assert gh.continued() == [3]
    assert list(gh.posted()) == [9]


def test_next_never_touches_an_asked_draft_or_a_ready_pr(env: dict[str, str]) -> None:
    gh = Gh(prs=[
        pr(1, "asked: not done after 4 jobs in a row"), pr(2, "stopped: out of turns", draft=False),
        pr(3, "asked: cancelled"), pr(4, "asked: failure"), pr(5, "asked: ended early with nothing committed"),
    ])

    job_queue.main(["", "next"], env, run=gh, now=NOW)

    assert gh.posted() == {}


def test_next_fills_the_place_of_a_draft_handed_to_the_owner(env: dict[str, str]) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "1"
    gh = Gh(prs=[pr(3, "stopped: out of turns")], queued=[(9, [], 10)], finish={3: "asked"})

    job_queue.main(["", "next"], env, run=gh, now=NOW)

    assert gh.continued() == [3]
    assert list(gh.posted()) == [9]


def spent_rounds(count: int = job_queue.ROUNDS) -> list[tuple[str, bool, float]]:
    return [(ME, False, 600)] + [(BOT, True, 500 - each) for each in range(count)]


def test_a_stopped_draft_with_rounds_left_keeps_a_new_issue_queued_and_is_continued(env: dict[str, str]) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "1"
    prs = [pr(3, "stopped: out of turns")]
    comments = {3: spent_rounds(job_queue.ROUNDS - 1)}
    held = Gh(prs=prs, comments=comments)

    job_queue.main(["", "gate"], labelled(env), run=held, now=NOW)

    assert output(env) == "queued=true\n"

    resumed = Gh(prs=prs, comments=comments, queued=[(9, [], 10)])

    job_queue.main(["", "next"], env, run=resumed, now=NOW)

    assert resumed.continued() == [3]
    assert resumed.unlabelled() == []


@pytest.mark.parametrize(
    "left",
    [pr(3, "asked: which way"), pr(3, "stopped: out of turns", draft=False), pr(3, "stopped: out of turns")],
    ids=["asked", "ready", "stopped with its rounds spent, not yet asked"],
)
def test_gate_lets_the_next_issue_start_beside_what_holds_nothing(env: dict[str, str], left: dict[str, object]) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "1"
    gh = Gh(prs=[left], comments={3: spent_rounds()})

    job_queue.main(["", "gate"], labelled(env), run=gh, now=NOW)

    assert output(env) == ""


def test_gate_counts_a_draft_whose_last_round_was_just_started(env: dict[str, str]) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "1"
    comments = [*spent_rounds(job_queue.ROUNDS - 1), (BOT, True, 2)]
    gh = Gh(prs=[pr(3, "stopped: out of turns")], comments={3: comments})

    job_queue.main(["", "gate"], labelled(env), run=gh, now=NOW)

    assert output(env) == "queued=true\n"


@pytest.mark.parametrize(("count", "queued"), [(0, "queued=true\n"), (job_queue.ROUNDS, "")])
def test_a_draft_whose_job_died_with_the_host_holds_its_place_only_while_it_has_rounds(
    env: dict[str, str], count: int, queued: str,
) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "1"
    gh = Gh(prs=[pr(3, updated=job_queue.STALE_MINUTES + 1)], comments={3: spent_rounds(count)})

    job_queue.main(["", "gate"], labelled(env), run=gh, now=NOW)

    assert output(env) == queued


@pytest.mark.parametrize("status", ["working", "stopped: failed before Claude"])
def test_next_leaves_a_waiting_draft_to_the_sweep_and_keeps_its_place(env: dict[str, str], status: str) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "1"
    gh = Gh(prs=[pr(3, status, updated=600, labels=["claude:waiting"])], queued=[(9, [], 10)])

    job_queue.main(["", "next"], env, run=gh, now=NOW)

    assert gh.continued() == []
    assert gh.posted() == {}


def test_a_draft_that_waited_past_any_limit_is_resumed_without_the_label(env: dict[str, str]) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "1"
    long = job_queue.WAITING_DAYS * 24 * 60 + 1
    gh = Gh(prs=[pr(3, updated=long, labels=["claude:waiting"])])

    job_queue.main(["", "next"], env, run=gh, now=NOW)

    assert gh.unlabelled() == ["repos/o/r/issues/3/labels/claude:waiting"]
    assert gh.continued() == [3]


def test_a_draft_that_waited_past_any_limit_with_no_rounds_holds_nothing(env: dict[str, str]) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "1"
    long = job_queue.WAITING_DAYS * 24 * 60 + 1
    gh = Gh(prs=[pr(3, updated=long, labels=["claude:waiting"])], comments={3: spent_rounds()})

    job_queue.main(["", "gate"], labelled(env), run=gh, now=NOW)

    assert output(env) == ""


def test_the_queue_counts_the_rounds_finish_gives() -> None:
    assert (job_queue.ROUNDS, job_queue.CONTINUE) == (job_finish.ROUNDS, job_finish.AUTO)


def test_next_counts_a_draft_it_just_continued_as_in_work(env: dict[str, str]) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "1"
    gh = Gh(prs=[pr(3, "stopped: out of turns")], comments={3: [(BOT, True, 2)]}, queued=[(9, [], 10)])

    job_queue.main(["", "next"], env, run=gh, now=NOW)

    assert gh.continued() == []
    assert gh.posted() == {}


def test_next_counts_an_issue_just_started_as_in_work(env: dict[str, str]) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "1"
    gh = Gh(recent=[(8, ["claude"]), (7, ["bug"])], queued=[(9, [], 10)])

    job_queue.main(["", "next"], env, run=gh, now=NOW)

    assert gh.posted() == {}


def test_next_warns_and_ends_well_when_it_cannot_start_something(env: dict[str, str]) -> None:
    class Failing(Gh):
        @override
        def __call__(self, *argv: str) -> str:
            if "-f" in argv:
                raise job_queue.subprocess.CalledProcessError(1, argv)
            return super().__call__(*argv)

    gh = Failing(prs=[pr(3, "stopped: out of turns")], queued=[(9, [], 10)])

    assert job_queue.main(["", "next"], env, run=gh, now=NOW) == 0


def test_next_ends_well_when_it_cannot_read(env: dict[str, str]) -> None:
    def broken(*argv: str) -> str:
        raise job_queue.subprocess.CalledProcessError(1, argv)

    assert job_queue.main(["", "next"], env, run=broken, now=NOW) == 0


def test_next_does_nothing_without_a_cap(env: dict[str, str]) -> None:
    env["CLAUDE_WORK_RUNNERS"] = "0"
    gh = Gh(queued=[(9, [], 10)])

    assert job_queue.main(["", "next"], env, run=gh, now=NOW) == 0
    assert gh == []


def test_an_unknown_command_gets_the_usage(env: dict[str, str]) -> None:
    assert job_queue.main(["", "jump"], env, run=Gh(), now=NOW) == 2


# starts that never ran


def job(
    name: str = "claude", conclusion: str = "failure", runner: str = "", steps: int = 0,
) -> dict[str, object]:
    return {"name": f"caller / {name}", "conclusion": conclusion, "runner_name": runner, "steps": steps}


class Lost(Gh):
    """gh over one open issue, #9, its comments, label events and runs."""

    def __init__(
        self,
        jobs: Iterable[dict[str, object]] = (job(),),
        notes: Iterable[tuple[str, str, float]] = (),
        events: Iterable[tuple[str, float]] = (("claude:full", 90),),
        labels: Iterable[str] = ("claude:full",),
        status: str = "completed",
        title: str = "Fix it",
        bodies: Iterable[str] = (),
        runs: Iterable[tuple[int, str, str]] | None = None,
    ) -> None:
        super().__init__()
        self.jobs, self.notes, self.events = list(jobs), list(notes), list(events)
        self.issue = {"number": 9, "title": "Fix it", "labels": list(labels)}
        self.runs = [(31, status, title)] if runs is None else list(runs)
        self.bodies = list(bodies)
        self.run_made: float = 90

    @override
    def __call__(self, *argv: str) -> str:  # noqa: PLR0911  (a fake that answers each call)
        path = argv[2] if len(argv) > 2 else ""
        if argv[0] != "gh" or "-f" in argv or "DELETE" in argv:
            return super().__call__(*argv)
        self.append(argv)
        if path.endswith("/issues?state=open&per_page=100") or ("since=" in path and self.recent):
            return json.dumps(self.issue)
        if path.endswith("/comments?per_page=100"):
            return "\n".join(json.dumps([user, body, ago(made)]) for user, body, made in self.notes)
        if path.endswith("/events"):
            if ".label.name ==" in argv[-1]:
                return "\n".join(ago(made) for name, made in self.events if name == "claude:queued")
            return "\n".join(json.dumps([name, ago(made)]) for name, made in self.events)
        if path.endswith("/actions/runs/9000"):
            return "5"
        if "/actions/workflows/5/runs" in path:
            return "\n".join(
                json.dumps({"id": i, "status": s, "title": t, "created": ago(self.run_made)}) for i, s, t in self.runs
            )
        if "/jobs?" in path:
            return "\n".join(json.dumps(each) for each in self.jobs)
        if "/pulls?state=all" in path:
            return "\n".join(json.dumps(body) for body in self.bodies)
        self.pop()
        return super().__call__(*argv)


@pytest.fixture
def next_env(env: dict[str, str]) -> dict[str, str]:
    return {**env, "GITHUB_RUN_ID": "9000"}


def requeued(env: dict[str, str], gh: Lost) -> str:
    assert job_queue.main(["", "next"], env, run=gh, now=NOW) == 0
    return gh.posted().get(9, "")


def mark(run_id: int, since: float = 200) -> str:
    return f"<!-- claude:auto-requeue since={ago(since)} run={run_id} -->\nBack in the queue."


FROM_QUEUE = "@claude continue\n\n<!-- claude:auto-queue -->\nA runner is free."


@pytest.mark.parametrize("conclusion", ["failure", "cancelled"])
def test_next_requeues_a_labelled_start_that_never_had_a_runner(
    next_env: dict[str, str], conclusion: str,
) -> None:
    gh = Lost(jobs=[job("work", "success", "hosted", 3), job(conclusion=conclusion)])

    said = requeued(next_env, gh)

    assert said.startswith(f"<!-- claude:auto-requeue since={ago(90)} run=31 -->")
    assert ("gh", "api", "repos/o/r/issues/9/labels", "-f", "labels[]=claude:queued") in gh.labelled()


def test_next_requeues_a_queue_start_keeping_when_it_was_first_queued(next_env: dict[str, str]) -> None:
    gh = Lost(notes=[(BOT, FROM_QUEUE, 60)], events=[("claude:full", 300), ("claude:queued", 200)])

    assert requeued(next_env, gh).startswith(f"<!-- claude:auto-requeue since={ago(200)} run=31 -->")


def test_next_requeues_when_the_first_job_never_had_a_runner(next_env: dict[str, str]) -> None:
    gh = Lost(jobs=[job("work"), job(conclusion="skipped")])

    assert "run=31" in requeued(next_env, gh)


@pytest.mark.parametrize(
    "gh",
    [
        Lost(status="queued"),
        Lost(status="in_progress"),
        Lost(jobs=[job(runner="r1", steps=4)]),
        Lost(jobs=[job(runner="r1")]),
        Lost(jobs=[job(conclusion="success", runner="r1", steps=9)]),
        Lost(jobs=[job("work", "success", "hosted", 3), job(conclusion="skipped")]),
        Lost(runs=[]),
        Lost(title="Another issue"),
        Lost(runs=[(32, "in_progress", "Fix it"), (31, "completed", "Fix it")]),
        Lost(notes=[(BOT, "Which way?", 60)]),
        Lost(notes=[(ME, "@claude continue", 60)]),
        Lost(notes=[(BOT, "A report.\n<!-- claude:auto-flaky -->", 60)]),
        Lost(bodies=["Closes #9"]),
        Lost(labels=["claude:full", "claude:queued"]),
        Lost(labels=["claude:full", "claude:waiting"]),
        Lost(labels=["claude:plan"]),
    ],
    ids=[
        "queued", "in-progress", "ran-and-failed", "runner-lost", "succeeded", "claude-skipped", "no-run",
        "another-title", "newer-run", "bot-spoke", "owner-spoke",
        "a-mark-that-starts-nothing", "had-a-pr", "queued-already", "waiting", "plan",
    ],
)
def test_next_leaves_an_issue_whose_start_is_not_lost(next_env: dict[str, str], gh: Lost) -> None:
    gh.clear()

    assert requeued(next_env, gh) == ""
    assert gh.labelled() == []


def test_next_gives_up_after_the_third_unrun_start_with_the_runs_linked(next_env: dict[str, str]) -> None:
    gh = Lost(notes=[(BOT, mark(11), 180), (BOT, mark(21), 120), (BOT, FROM_QUEUE, 60)])

    said = requeued(next_env, gh)

    assert said.startswith("<!-- claude:auto-unstarted -->")
    assert all(f"https://github.com/o/r/actions/runs/{run_id}" in said for run_id in (11, 21, 31))
    assert gh.labelled() == []


def test_next_counts_unrun_starts_since_the_owner_last_spoke(next_env: dict[str, str]) -> None:
    gh = Lost(notes=[(BOT, mark(11), 180), (BOT, mark(21), 120), (ME, "try again", 90), (BOT, FROM_QUEUE, 60)])

    assert "auto-requeue" in requeued(next_env, gh)


def test_an_issue_given_up_holds_no_place(next_env: dict[str, str]) -> None:
    gh = Lost(notes=[(BOT, "<!-- claude:auto-unstarted -->\nIt waits for you.", 5)])
    gh.recent = [(9, ["claude:full"])]
    gh.queued = [(8, ["claude:full", "claude:queued"], 20)]
    next_env["CLAUDE_WORK_RUNNERS"] = "1"

    job_queue.main(["", "next"], next_env, run=gh, now=NOW)

    assert 8 in gh.posted()


def test_a_requeued_issue_keeps_its_turn(next_env: dict[str, str]) -> None:
    gh = Gh(queued=[(8, [], 50), (9, [], 5)])
    original = gh.__class__.__call__

    def run(*argv: str) -> str:
        if argv[2:3] == ("repos/o/r/issues/9/comments?per_page=100",):
            return json.dumps([BOT, mark(31, since=70), ago(5)])
        return original(gh, *argv)

    assert job_queue.queue(run, next_env) == [9, 8]


@pytest.mark.parametrize(("runner", "flags"), [("", ("--unrun",)), ("r1", ())])
def test_next_says_when_a_drafts_last_continue_never_ran(
    next_env: dict[str, str], runner: str, flags: tuple[str, ...],
) -> None:
    drafts = Gh(prs=[{**pr(1, updated=200), "title": "Fix it"}], comments={1: [(BOT, True, 190)]})
    runs = Lost(jobs=[job(runner=runner, steps=1 if runner else 0)])

    def run(*argv: str) -> str:
        if argv[0] == "gh" and ("/actions/" in argv[2]):
            return runs(*argv)
        return drafts(*argv)

    job_queue.main(["", "next"], next_env, run=run, now=NOW)

    assert [call[4:] for call in drafts if call[0] == "claude-job-finish"] == [flags]


def test_a_cost_comment_after_a_continue_does_not_hide_that_it_never_ran(next_env: dict[str, str]) -> None:
    drafts = Gh(
        prs=[{**pr(1, updated=200), "title": "Fix it"}], comments={1: [(BOT, True, 190), (BOT, "cost", 189)]},
    )
    runs = Lost()

    def run(*argv: str) -> str:
        if argv[0] == "gh" and "/actions/" in argv[2]:
            return runs(*argv)
        return drafts(*argv)

    job_queue.main(["", "next"], next_env, run=run, now=NOW)

    assert [call[4:] for call in drafts if call[0] == "claude-job-finish"] == [("--unrun",)]


def test_a_draft_just_continued_is_seen_past_the_cost_comment(env: dict[str, str]) -> None:
    gh = Gh(prs=[pr(1, "stopped", updated=5)], comments={1: [(BOT, True, 5), (BOT, "cost", 4)]})

    job_queue.main(["", "next"], {**env, "GITHUB_RUN_ID": "9000"}, run=gh, now=NOW)

    assert gh.continued() == []


def test_the_requeue_comment_says_how_to_stop_it(next_env: dict[str, str]) -> None:
    assert "remove its working label and `claude:queued`" in requeued(next_env, Lost())


FLAKY = "@claude fix this flaky test\n\n<!-- claude:auto-flaky -->"


def test_a_start_that_went_past_the_queue_is_posted_again_not_queued(next_env: dict[str, str]) -> None:
    gh = Lost(notes=[(BOT, FLAKY, 60)])

    said = requeued(next_env, gh)

    assert said == f"{FLAKY}\n<!-- claude:auto-requeue since={ago(60)} run=31 -->"
    assert gh.labelled() == []


def test_a_start_posted_again_carries_one_mark(next_env: dict[str, str]) -> None:
    gh = Lost(notes=[(BOT, f"{FLAKY}\n<!-- claude:auto-requeue since={ago(200)} run=11 -->", 60)])

    assert requeued(next_env, gh) == f"{FLAKY}\n<!-- claude:auto-requeue since={ago(200)} run=31 -->"


def test_unrun_starts_before_a_job_that_ran_do_not_count(next_env: dict[str, str]) -> None:
    gh = Lost(notes=[(BOT, mark(11), 300), (BOT, mark(21), 250), (BOT, "No cause found.", 200), (BOT, FLAKY, 60)])

    assert "auto-flaky" in requeued(next_env, gh)


def holding(next_env: dict[str, str], gh: Lost) -> int:
    gh.recent = [(9, ["claude:full"])]
    return job_queue.starting(gh, next_env, [], NOW)


@pytest.mark.parametrize(
    ("runs", "held"),
    [
        ([(31, "completed", "Fix it")], 0),
        ([(31, "queued", "Fix it")], 1),
        ([(31, "in_progress", "Fix it")], 1),
        ([(9000, "in_progress", "Fix it")], 0),
        ([], 1),
    ],
    ids=["finished", "queued", "in progress", "the run asking", "none listed"],
)
def test_an_issue_holds_a_place_only_while_a_run_of_it_may_work(
    next_env: dict[str, str], runs: list[tuple[int, str, str]], held: int,
) -> None:
    gh = Lost(runs=runs, notes=[(BOT, FLAKY, 20), (BOT, "No cause found.", 5)])

    assert holding(next_env, gh) == held


def test_a_label_start_not_yet_listed_holds(next_env: dict[str, str]) -> None:
    gh = Lost(events=[("claude:full", 1)])

    assert holding(next_env, gh) == 1


def test_an_issue_holds_as_before_when_the_runs_cannot_be_read(env: dict[str, str]) -> None:
    gh = Lost()

    assert holding(env, gh) == 1


def test_next_after_a_finished_flaky_job_starts_a_queued_issue(next_env: dict[str, str]) -> None:
    gh = Lost(runs=[(9000, "in_progress", "Fix it")], notes=[(BOT, FLAKY, 20), (BOT, "No cause found.", 5)])
    gh.recent = [(9, ["claude:full"])]
    gh.queued = [(8, ["claude:full", "claude:queued"], 20)]
    next_env["CLAUDE_WORK_RUNNERS"] = "1"

    job_queue.main(["", "next"], next_env, run=gh, now=NOW)

    assert 8 in gh.posted()


# A draft holds a place only while a job of it may run


def titled(number: int, title: str, *, updated: float) -> dict[str, object]:
    """A bot's draft with a title, as the runs are listed by it."""
    return {**pr(number, updated=updated), "title": title}


@pytest.mark.parametrize(
    ("runs", "held"),
    [
        ([(31, "completed", "Feature one")], 0),
        ([(31, "queued", "Feature one")], 1),
        ([(31, "in_progress", "Feature one")], 1),
        ([(31, "in_progress", "Another")], 0),
        ([], 0),
    ],
    ids=["finished", "queued", "in progress", "another title", "none listed"],
)
def test_a_working_draft_holds_a_place_only_while_its_run_may_work(
    next_env: dict[str, str], runs: list[tuple[int, str, str]], held: int,
) -> None:
    gh = Lost(runs=runs)
    gh.prs = [titled(1, "Feature one", updated=40)]

    assert len(job_queue.busy(gh, next_env, job_queue.pulls(gh, next_env), NOW)) == held


def test_a_draft_set_just_now_holds_its_place_whatever_its_run(next_env: dict[str, str]) -> None:
    gh = Lost(runs=[(31, "completed", "Feature one")])
    gh.prs = [titled(1, "Feature one", updated=5)]

    assert len(job_queue.busy(gh, next_env, job_queue.pulls(gh, next_env), NOW)) == 1


def test_a_finished_draft_run_does_not_hold_a_new_issue_at_the_cap(next_env: dict[str, str]) -> None:
    gh = Lost(runs=[(31, "completed", "Feature one")])
    gh.prs = [titled(1, "Feature one", updated=40)]
    next_env["CLAUDE_WORK_RUNNERS"] = "1"

    job_queue.main(["", "gate"], labelled(next_env), run=gh, now=NOW)

    assert output(next_env) == ""
    assert gh.labelled() == []


# A part of an issue done in parts is a new draft, so the gate holds it


def commented(env: dict[str, str], body: str, number: int = 9) -> dict[str, str]:
    """The environment of a job started by a comment on an issue."""
    labels = [{"name": "claude:full"}]
    event = {
        "action": "created",
        "comment": {"body": body, "user": {"id": int(BOT)}},
        "issue": {"number": number, "labels": labels},
    }
    Path(env["GITHUB_EVENT_PATH"]).write_text(json.dumps(event))
    env["GITHUB_EVENT_NAME"] = "issue_comment"
    return env


def test_a_next_part_at_the_cap_is_queued_not_started(next_env: dict[str, str]) -> None:
    gh = Lost(runs=[])
    gh.prs = [titled(1, "A", updated=5), titled(2, "B", updated=5)]
    part = commented(next_env, f"@{job_queue.BOT} continue\n{job_queue.NEXT_PART} #749 -->")

    job_queue.main(["", "gate"], part, run=gh, now=NOW)

    assert output(next_env) == "queued=true\n"
    assert gh.labelled() == [("gh", "api", "repos/o/r/issues/9/labels", "-f", f"labels[]={job_queue.QUEUED}")]


def test_a_next_part_under_the_cap_starts(next_env: dict[str, str]) -> None:
    gh = Lost(runs=[])
    gh.prs = [titled(1, "A", updated=5)]
    part = commented(next_env, f"@{job_queue.BOT} continue\n{job_queue.NEXT_PART} #749 -->")

    job_queue.main(["", "gate"], part, run=gh, now=NOW)

    assert output(next_env) == ""


def test_a_continue_of_a_draft_at_the_cap_still_passes(next_env: dict[str, str]) -> None:
    gh = Lost(runs=[])
    gh.prs = [titled(1, "A", updated=5), titled(2, "B", updated=5)]
    cont = commented(next_env, f"@{job_queue.BOT} continue\n{job_queue.CONTINUE}")

    job_queue.main(["", "gate"], cont, run=gh, now=NOW)

    assert output(next_env) == ""
    assert gh.labelled() == []


def test_a_next_part_with_an_open_pr_of_the_issue_passes(next_env: dict[str, str]) -> None:
    gh = Lost(runs=[])
    gh.prs = [pr(1, issue=9), pr(2)]
    part = commented(next_env, f"@{job_queue.BOT} continue\n{job_queue.NEXT_PART} #749 -->")

    job_queue.main(["", "gate"], part, run=gh, now=NOW)

    assert output(next_env) == ""


def test_a_draft_run_under_its_issues_title_holds_its_place(next_env: dict[str, str]) -> None:
    gh = Lost(runs=[(31, "in_progress", "Add X")])
    gh.prs = [titled(1, "Add X endpoint", updated=45)]
    gh.prs[0]["body"] = "Closes #9\n\nStatus: working"

    assert job_queue.running(
        job_queue.pulls(gh, next_env)[0], [{"id": 31, "status": "in_progress", "title": "Add X", "created": ""}],
        NOW, frozenset({"Add X endpoint", "Add X"}),
    )


def test_a_next_part_by_someone_else_is_not_held(next_env: dict[str, str]) -> None:
    gh = Lost(runs=[])
    gh.prs = [titled(1, "A", updated=5), titled(2, "B", updated=5)]
    part = commented(next_env, f"@{job_queue.BOT} continue\n{job_queue.NEXT_PART} #749 -->")
    event = json.loads(Path(next_env["GITHUB_EVENT_PATH"]).read_text())
    event["comment"]["user"]["id"] = 5
    Path(next_env["GITHUB_EVENT_PATH"]).write_text(json.dumps(event))

    job_queue.main(["", "gate"], part, run=gh, now=NOW)

    assert output(next_env) == ""
