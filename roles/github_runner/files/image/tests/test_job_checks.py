import io
import json
import subprocess
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast, override

import job_checks
import pytest

REPO = "o/r"
ENV = {"GITHUB_REPOSITORY": REPO, "GITHUB_WORKFLOW": "Claude", "GITHUB_RUN_ID": "9", "CLAUDE_ALLOWED_IDS": "[5]"}
CREATED = "2026-11-12T04:37:42Z"
LINK = "https://github.com/o/r/actions/runs/11/job/22"
LOG = "lint\tstep\t2026-11-06T15:39:23.8563182Z 1: CT1 Title does not start\n"


def check(name: str = "unit", bucket: str = "pass", workflow: str = "Tests", link: str = LINK) -> dict[str, str]:
    return {"name": name, "bucket": bucket, "workflow": workflow, "link": link}


def done(stdout: str = "", stderr: str = "", code: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout, stderr)


def changed(
    path: str, patch: str | None = "@@ -1 +1 @@\n-old\n+new", sha: str = "b1", status: str = "modified",
) -> dict[str, str | None]:
    return {"filename": path, "previous_filename": None, "status": status, "sha": sha, "patch": patch}


class GitHub:
    """gh, with one answer to `gh pr checks` per call, the last one repeating."""

    def __init__(
        self,
        *answers: list[dict[str, str]] | subprocess.CompletedProcess[str],
        base: Sequence[str] = (),
        mergeable: Sequence[str] | subprocess.CompletedProcess[str] = ("MERGEABLE",),
        asked: dict[str, list[dict[str, Any]] | subprocess.CompletedProcess[str]] | None = None,
        created: str | subprocess.CompletedProcess[str] = CREATED,
        pr: dict[str, Any] | subprocess.CompletedProcess[str] | None = None,
        since: Sequence[str] | subprocess.CompletedProcess[str] = (),
        compares: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self.answers, self.base = list(answers), base
        self.mergeable = mergeable if isinstance(mergeable, subprocess.CompletedProcess) else list(mergeable)
        self.calls: list[tuple[str, ...]] = []
        self.asked, self.created = asked or {}, created
        self.pr = pr if pr is not None else {"labels": [], "body": "", "headRefOid": "abc", "baseRefName": "main"}
        self.since, self.compares = since, compares

    def __call__(self, *argv: str) -> subprocess.CompletedProcess[str]:  # noqa: C901, PLR0911, PLR0912  (a fake that answers each gh call)
        self.calls.append(argv)
        if argv[:3] == ("gh", "pr", "checks"):
            answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
            if isinstance(answer, subprocess.CompletedProcess):
                return cast("subprocess.CompletedProcess[str]", answer)
            return done(json.dumps(answer))
        if argv[:3] == ("gh", "run", "view"):
            return done(LOG)
        if argv[:3] == ("gh", "pr", "view") and "labels,body,headRefOid,baseRefName" in argv:
            if isinstance(self.pr, subprocess.CompletedProcess):
                return cast("subprocess.CompletedProcess[str]", self.pr)
            return done(json.dumps(self.pr))
        if argv[:3] == ("gh", "pr", "view") and "baseRefName,mergeable" in argv:
            if isinstance(self.mergeable, subprocess.CompletedProcess):
                return cast("subprocess.CompletedProcess[str]", self.mergeable)
            said = self.mergeable.pop(0) if len(self.mergeable) > 1 else self.mergeable[0]
            return done(json.dumps({"baseRefName": "main", "mergeable": said}))
        if argv[:3] == ("gh", "pr", "view"):
            return done("abc\n")
        if argv[:2] == ("gh", "api") and argv[2] == "repos/o/r/actions/runs/9":
            if isinstance(self.created, subprocess.CompletedProcess):
                return cast("subprocess.CompletedProcess[str]", self.created)
            return done(self.created + "\n")
        if argv[:2] == ("gh", "api") and "--paginate" in argv:
            _, _, _, where, _, what = argv[2].split("?")[0].split("/")
            answer = self.asked.get(f"{where}/{what}", [])
            if isinstance(answer, subprocess.CompletedProcess):
                return cast("subprocess.CompletedProcess[str]", answer)
            return done("\n".join(json.dumps(each) for each in answer))
        if argv[:2] == ("gh", "api") and "/compare/" in argv[2]:
            if self.compares is not None:
                return done(json.dumps(self.compares[argv[2].split("/compare/")[1]]))
            if isinstance(self.since, subprocess.CompletedProcess):
                return cast("subprocess.CompletedProcess[str]", self.since)
            files = [changed(path) for path in self.since]
            return done(json.dumps({"status": "ahead", "files": files}))
        if argv[:2] == ("gh", "api"):
            return done(json.dumps(list(self.base)))
        raise AssertionError(argv)


class Clock:
    def __init__(self) -> None:
        self.now: float = 0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def run_wait(github: GitHub) -> tuple[list[dict[str, Any]], float]:
    clock = Clock()
    return job_checks.wait("3", REPO, ENV, github, clock, clock.sleep), clock.now


def test_a_passing_check_is_not_believed_before_the_others_can_appear() -> None:
    checks, waited = run_wait(GitHub([check()], [check(), check("style", "pending")], [check(), check("style")]))
    assert waited >= job_checks.SETTLE
    assert [c["name"] for c in checks] == ["unit", "style"]


def test_waiting_stops_at_the_limit() -> None:
    checks, waited = run_wait(GitHub([check(bucket="pending")]))
    assert waited >= job_checks.LIMIT
    assert job_checks.result("3", REPO, checks, GitHub([])) == 3


EARLY = [check("lint", "fail"), check("unit", "pending")]
LATE = [check("lint", "fail"), check("unit")]


def waited_for(
    github: GitHub, argv: list[str], monkeypatch: pytest.MonkeyPatch, env: Mapping[str, str] = ENV,
) -> tuple[int, float]:
    clock = Clock()
    real = job_checks.wait

    def timed(
        number: str, repo: str, env: Mapping[str, str], run: job_checks.Run, *, fail_fast: bool = False,
        limit: float = job_checks.LIMIT,
    ) -> list[job_checks.Check]:
        return real(number, repo, env, run, clock, clock.sleep, fail_fast=fail_fast, limit=limit)

    monkeypatch.setattr(job_checks, "wait", timed)
    return job_checks.main(argv, env, run=github), clock.now


def stopping_in(tmp_path: Path, seconds: float) -> dict[str, str]:
    (tmp_path / job_checks.STOP).write_text(f"{time.time() + seconds}\n")
    return {**ENV, "RUNNER_TEMP": str(tmp_path)}


@pytest.mark.parametrize("argv", [["3"], ["3", "--rerun"]])
def test_a_wait_ends_by_the_parts_stop_time_and_says_why(
    argv: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    env = stopping_in(tmp_path, 120)

    code, waited = waited_for(GitHub([check("unit", "pending")]), argv, monkeypatch, env)

    assert code == 3
    assert waited <= 120 + job_checks.POLL
    out = capsys.readouterr().out
    assert "Time is up: this part stops by" in out
    assert "asked to be rerun" not in out


def test_a_wait_past_the_stop_time_reads_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    code, waited = waited_for(GitHub([check()]), ["3"], monkeypatch, stopping_in(tmp_path, -5))

    assert (code, waited) == (0, 0)
    assert "Time is up" in capsys.readouterr().out


def test_a_part_with_time_left_waits_as_ever(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    env = stopping_in(tmp_path, 3600)

    code, waited = waited_for(GitHub([check("unit", "pending")]), ["3"], monkeypatch, env)

    assert code == 3
    assert waited >= job_checks.LIMIT
    assert "Time is up" not in capsys.readouterr().out


@pytest.mark.parametrize("bucket", ["fail", "cancel"])
def test_a_failure_returns_before_the_pending_checks_and_names_them(
    bucket: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    github = GitHub([check("lint", bucket), check("unit", "pending")])

    code, waited = waited_for(github, ["3"], monkeypatch)

    assert code == 1
    assert job_checks.SETTLE <= waited < job_checks.LIMIT
    out = capsys.readouterr().out
    assert "FAILED: Tests / lint" in out
    assert "Still running: Tests / unit" in out


def test_pending_checks_with_no_failure_are_waited_for_to_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    code, waited = waited_for(GitHub([check("unit", "pending")]), ["3"], monkeypatch)

    assert code == 3
    assert waited >= job_checks.LIMIT


def test_rerun_waits_for_every_check_after_a_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(job_checks, "ask_rerun", lambda *_: None)
    github = GitHub(EARLY, EARLY, EARLY, EARLY, LATE)

    code, waited = waited_for(github, ["3", "--rerun"], monkeypatch)

    assert code == 1
    assert waited > job_checks.SETTLE
    assert "Still running" not in capsys.readouterr().out


def test_rerun_asks_nothing_and_exits_3_while_checks_run_at_the_limit(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    asked = []
    monkeypatch.setattr(job_checks, "ask_rerun", lambda *args: asked.append(args))

    code, waited = waited_for(GitHub(EARLY), ["3", "--rerun"], monkeypatch)

    assert (code, asked) == (3, [])
    assert waited >= job_checks.LIMIT
    assert "run this again" in capsys.readouterr().out


def test_now_reads_once_without_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    github = GitHub([check("unit", "pending")])

    code, waited = waited_for(github, ["3", "--now"], monkeypatch)

    assert (code, waited) == (3, 0)
    assert [call[:3] for call in github.calls].count(("gh", "pr", "checks")) == 1


def test_now_with_rerun_gets_the_usage() -> None:
    github = GitHub([check()])

    assert job_checks.main(["3", "--now", "--rerun"], ENV, run=github) == 2
    assert github.calls == []


def test_ready_waits_past_a_failure_for_the_checks_still_running() -> None:
    clock = Clock()

    assert job_checks.ready("https://github.com/o/r/pull/3", ENV, GitHub(EARLY), clock, clock.sleep) == 1
    assert clock.now >= job_checks.LIMIT


def test_the_jobs_own_run_is_left_out() -> None:
    github = GitHub([check(), check("claude", "pending", "Claude")])
    assert [c["name"] for c in job_checks.read("3", REPO, ENV, github)] == ["unit"]


def test_a_pr_with_no_checks_has_nothing_to_wait_for(capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(done(stderr="no checks reported on the 'x' branch", code=1))
    assert job_checks.read("3", REPO, ENV, github) == []
    assert job_checks.result("3", REPO, [], github) == 0
    assert "no checks" in capsys.readouterr().out


def test_checks_all_skipped_on_a_draft_say_ci_tried_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    assert job_checks.result("3", REPO, [check(bucket="skipping"), check("lint", "skipping")], GitHub([])) == 0
    out = capsys.readouterr().out
    assert "Skipped: all 2 checks" in out
    assert "after `gh pr ready`, run claude-job-checks again" in out


def test_one_check_run_among_the_skipped_ones_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert job_checks.result("3", REPO, [check(bucket="skipping"), check("lint")], GitHub([])) == 0
    assert "Passed: all 2 checks." in capsys.readouterr().out


def test_a_failure_comes_with_its_log_without_the_timestamps(capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub([])
    assert job_checks.result("3", REPO, [check("lint", "fail", "Prek"), check()], github) == 1
    out = capsys.readouterr().out
    assert "FAILED: Prek / lint\n" in out
    assert "1: CT1 Title does not start" in out
    assert "2026-11-06" not in out
    assert ("gh", "run", "view", "11", "--job", "22", "--log-failed", "-R", REPO) in github.calls


def test_a_failure_the_base_shares_says_so(capsys: pytest.CaptureFixture[str]) -> None:
    job_checks.result("3", REPO, [check("lint", "fail")], GitHub([], base=["lint"]))
    assert "FAILED: Tests / lint (also failing on the base)" in capsys.readouterr().out


def test_a_cancelled_check_is_no_pass() -> None:
    assert job_checks.result("3", REPO, [check(bucket="cancel")], GitHub([])) == 1


def test_a_log_it_cannot_read_still_reports_the_failure(capsys: pytest.CaptureFixture[str]) -> None:
    def run(*argv: str) -> subprocess.CompletedProcess[str]:
        return done(stderr="HTTP 403", code=1)

    assert job_checks.result("3", REPO, [check(bucket="fail")], run) == 1
    assert "log unreadable: HTTP 403" in capsys.readouterr().out


def test_checks_it_cannot_read_are_an_error(capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(done(stderr="Resource not accessible by integration", code=1))
    assert job_checks.main(["3"], ENV, run=github) == 2
    assert "Resource not accessible" in capsys.readouterr().err


def hook(command: str, github: GitHub) -> int:
    return job_checks.hook(ENV, io.StringIO(json.dumps({"tool_input": {"command": command}})), github)


@pytest.mark.parametrize(
    "command",
    [
        "git status",
        "gh pr view 3",
        'gh pr comment 3 --body "run gh pr ready 3 when you like"',
        "gh pr ready --undo 3",
    ],
)
def test_the_hook_lets_other_commands_through_without_asking_github(command: str) -> None:
    github = GitHub([check(bucket="fail")])
    assert hook(command, github) == 0
    assert github.calls == []


def test_the_hook_passes_a_green_pr() -> None:
    assert hook("gh pr ready 3", GitHub([check()])) == 0


@pytest.mark.parametrize("bucket", ["fail", "cancel", "pending"])
def test_the_hook_blocks_a_pr_not_yet_green(bucket: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert hook("gh pr ready 3", GitHub([check("lint", bucket)])) == 2
    assert "Blocked" in capsys.readouterr().err


def test_the_hook_blocks_when_it_cannot_read() -> None:
    assert hook("gh pr ready 3", GitHub(done(stderr="HTTP 403", code=1))) == 2


def test_the_hook_blocks_a_ready_that_names_no_pr(capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub([check()])
    assert hook("cd ../other && gh pr ready", github) == 2
    assert github.calls == []
    assert "name the PR" in capsys.readouterr().err


@pytest.mark.parametrize(
    "command",
    [
        "gh pr ready 4 -R o/other",
        "gh pr ready --repo o/other 4",
        "date && gh pr ready https://github.com/o/other/pull/4",
    ],
)
def test_the_hook_reads_the_pr_it_names(command: str) -> None:
    github = GitHub([check()])
    assert hook(command, github) == 0
    asked = [call[2] for call in github.calls if "--paginate" in call]
    assert asked == [f"repos/o/other/{path}?per_page=100" for path in ("issues/4/comments", "pulls/4/reviews", "pulls/4/comments")]
    view = next(call for call in github.calls if call[:3] == ("gh", "pr", "view"))
    assert view[3:6] == ("4", "-R", "o/other")


def gate(github: GitHub) -> tuple[str | None, float]:
    clock = Clock()
    return job_checks.refusal("3", ENV, github, sleep=clock.sleep), clock.now


def asks_of_mergeable(github: GitHub) -> int:
    return len([call for call in github.calls if "baseRefName,mergeable" in call])


def test_the_hook_blocks_a_pr_that_conflicts_with_its_base(capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub([check()], mergeable=["CONFLICTING"])
    assert hook("gh pr ready 3", github) == 2
    err = capsys.readouterr().err
    assert "o/r#3 conflicts with `main`" in err
    assert "git rebase origin/main" in err
    assert not [call for call in github.calls if call[:3] == ("gh", "pr", "checks")]


def test_a_pr_that_merges_is_ready_without_asking_how_far_behind_it_is() -> None:
    github = GitHub([check()])
    assert gate(github) == (None, 0)
    assert not [call for call in github.calls if "/compare/" in " ".join(call)]


def test_an_unknown_merge_is_asked_again_until_github_says() -> None:
    github = GitHub([check()], mergeable=["UNKNOWN", "CONFLICTING"])
    reason, waited = gate(github)
    assert reason is not None and "conflicts with `main`" in reason
    assert (asks_of_mergeable(github), waited) == (2, job_checks.WAIT)


@pytest.mark.parametrize(("bucket", "passes"), [("pass", True), ("fail", False)])
def test_a_merge_github_never_says_is_left_to_the_checks(bucket: str, passes: bool) -> None:
    github = GitHub([check(bucket=bucket)], mergeable=["UNKNOWN"])
    reason, _ = gate(github)
    assert (reason is None) is passes
    assert asks_of_mergeable(github) == job_checks.TRIES


@pytest.mark.parametrize("answer", [done(stderr="HTTP 404", code=1), done(json.dumps({"baseRefName": "main", "mergeable": None}))])
def test_the_hook_blocks_when_it_cannot_tell_whether_the_pr_conflicts(
    answer: subprocess.CompletedProcess[str], capsys: pytest.CaptureFixture[str],
) -> None:
    assert hook("gh pr ready 3", GitHub([check()], mergeable=answer)) == 2
    assert "conflicts with its base could not be read" in capsys.readouterr().err


def test_the_undo_asks_nothing_about_the_base() -> None:
    github = GitHub([check()], mergeable=["CONFLICTING"])
    assert hook("gh pr ready --undo 3", github) == 0
    assert github.calls == []


def said(
    at: str, user: int = 5, body: str | None = "@claude continue", url: str = "https://github.com/o/r/pull/3#c1",
) -> dict[str, Any]:
    return {"user": user, "at": at, "url": url, "body": body}


LATER = "2026-11-12T07:10:57Z"


@pytest.mark.parametrize("where", ["issues/comments", "pulls/reviews", "pulls/comments"])
def test_the_hook_blocks_a_ready_while_the_user_asked_since_the_job_started(where: str, capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub([check()], asked={where: [said(LATER)]})
    assert hook("gh pr ready 3", github) == 2
    err = capsys.readouterr().err
    assert "the user asked for more on o/r#3: https://github.com/o/r/pull/3#c1" in err
    assert "leave the PR a draft" in err
    assert "What stays red" not in err


@pytest.mark.parametrize(
    "comment",
    [
        said("2026-11-12T04:30:00Z"),
        said(CREATED),
        said(LATER, user=77),
        said(LATER, body="looks good, thanks"),
        said(LATER, body=None),
    ],
    ids=["before the run", "the trigger itself", "not on the allow-list", "no mention", "empty review"],
)
def test_the_hook_passes_what_asked_nothing_since(comment: dict[str, Any]) -> None:
    assert hook("gh pr ready 3", GitHub([check()], asked={"issues/comments": [comment]})) == 0


def test_the_hook_blocks_when_it_cannot_read_what_was_asked(capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub([check()], asked={"pulls/reviews": done(stderr="HTTP 403", code=1)})
    assert hook("gh pr ready 3", github) == 2
    assert "since this job started could not be read (HTTP 403)" in capsys.readouterr().err


def test_the_hook_blocks_without_the_run_to_compare_with(capsys: pytest.CaptureFixture[str]) -> None:
    env = {key: value for key, value in ENV.items() if key != "GITHUB_RUN_ID"}
    github = GitHub([check()])
    assert job_checks.hook(env, io.StringIO(json.dumps({"tool_input": {"command": "gh pr ready 3"}})), github) == 2
    assert "GITHUB_RUN_ID" in capsys.readouterr().err


def test_a_ready_blocked_for_its_checks_still_says_how_to_fix_them(capsys: pytest.CaptureFixture[str]) -> None:
    assert hook("gh pr ready 3", GitHub([check("lint", "fail")])) == 2
    assert "What stays red stays a draft" in capsys.readouterr().err


def test_waiting_says_true_when_the_user_asked_since(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    output = tmp_path / "output"
    github = GitHub([check()], asked={"issues/comments": [said(LATER)]})
    assert job_checks.main(["--waiting", "3"], {**ENV, "GITHUB_OUTPUT": str(output)}, run=github) == 0
    assert output.read_text() == "waiting=true\n"
    assert "::notice::" in capsys.readouterr().out


def test_waiting_says_false_when_nobody_did(tmp_path: Path) -> None:
    output = tmp_path / "output"
    assert job_checks.main(["--waiting", "3"], {**ENV, "GITHUB_OUTPUT": str(output)}, run=GitHub([check()])) == 0
    assert output.read_text() == "waiting=false\n"


def test_waiting_lets_the_rebase_run_when_it_cannot_read(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    output = tmp_path / "output"
    github = GitHub([check()], created=done(stderr="HTTP 502", code=1))
    assert job_checks.main(["--waiting", "3"], {**ENV, "GITHUB_OUTPUT": str(output)}, run=github) == 0
    assert output.read_text() == "waiting=false\n"
    assert "::warning::" in capsys.readouterr().out


def test_a_bot_named_in_capitals_is_still_found_in_a_lowered_body(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib

    monkeypatch.setenv("CLAUDE_BOT", "MyBot")
    try:
        assert importlib.reload(job_checks).MENTION == "@mybot"
    finally:
        monkeypatch.delenv("CLAUDE_BOT")
        importlib.reload(job_checks)


SHA = "0123abc"
PASSED = f"Closes #1\n\n<details><summary>Tried: ✅ passed, at {SHA}, profile try</summary>\n\nall lines\n</details>\n"


def pr(*labels: str, body: str = PASSED) -> dict[str, Any]:
    return {"labels": [{"name": name} for name in labels], "body": body, "headRefOid": "abc", "baseRefName": "main"}


@pytest.mark.parametrize("labels", [(), ("claude",), ("claude:review",), ("claude:ui",), ("claude:plan", "claude:ui")])
def test_a_level_with_no_tester_needs_no_tried_section(labels: tuple[str, ...]) -> None:
    github = GitHub([check()], pr=pr(*labels, body="Closes #1"))
    assert hook("gh pr ready 3", github) == 0
    assert not [call for call in github.calls if "/compare/0123abc" in " ".join(call)]


@pytest.mark.parametrize("labels", [("claude:full",), ("claude:review", "claude:ui"), ("claude:full", "claude:ui")])
@pytest.mark.parametrize(
    "body",
    [
        "Closes #1",
        "<details><summary>Tester: ✅ passed</summary></details>",
        "<details><summary>Tried: not tried: no preview</summary></details>",
        "<details><summary>Tried: ❌ failed, at 0123abc</summary></details>",
        "<details><summary>Progress</summary>\nTried: ✅ passed, at 0123abc\n</details>",
    ],
)
def test_a_tested_level_with_no_passed_tried_section_is_refused(
    labels: tuple[str, ...], body: str, capsys: pytest.CaptureFixture[str],
) -> None:
    assert hook("gh pr ready 3", GitHub([check()], pr=pr(*labels, body=body))) == 2
    err = capsys.readouterr().err
    assert 'no "Tried" section' in err
    assert "call `tester`" in err
    assert "Status: asked" in err


@pytest.mark.parametrize("since", [[], ["docs/guide.md"], ["README.md", "docs/shots/board.png", "roles/x/CLAUDE.md"]])
def test_a_pass_with_only_docs_changed_since_lets_it_through(since: list[str]) -> None:
    github = GitHub([check()], pr=pr("claude:full"), since=since)
    assert hook("gh pr ready 3", github) == 0
    assert ("gh", "api", f"repos/o/r/compare/{SHA}...abc") in [call[:3] for call in github.calls]


def amended(
    then: list[dict[str, str | None]], now: list[dict[str, str | None]], status: str = "diverged",
) -> GitHub:
    compares = {
        f"{SHA}...abc": {"status": status, "files": [changed("src/everything.ts")]},
        f"main...{SHA}": {"status": "ahead", "files": then},
        "main...abc": {"status": "ahead", "files": now},
    }
    return GitHub([check()], pr=pr("claude:full"), compares=compares)


CODE = changed("src/board.ts")
NOTE = changed("docs/guide.md", "@@ -1 +1 @@\n-a long line\n+a long\n+line")


@pytest.mark.parametrize(
    ("then", "now"),
    [
        ([CODE, changed("docs/guide.md")], [CODE, NOTE]),
        ([CODE], [changed("src/board.ts", "@@ -41,2 +57,2 @@ def moved():\n context\n-old\n+new", sha="b2")]),
        ([changed("logo.png", None)], [changed("logo.png", None)]),
    ],
    ids=["a markdown line amended", "hunks moved by a rebase", "the same binary"],
)
def test_an_amended_head_with_the_same_code_change_is_let_through(
    then: list[dict[str, str | None]], now: list[dict[str, str | None]],
) -> None:
    assert hook("gh pr ready 3", amended(then, now)) == 0


@pytest.mark.parametrize(
    ("then", "now"),
    [
        ([CODE, changed("src/api.ts")], [changed("src/board.ts", "@@ -1 +1 @@\n-old\n+other"), changed("src/api.ts")]),
        ([changed("src/board.ts", None)], [changed("src/board.ts", None, sha="b2")]),
        ([CODE], []),
        ([], [CODE]),
        ([CODE], [changed("src/board.ts", status="added")]),
    ],
    ids=["a line or a resolved conflict", "another binary", "no longer changed", "newly changed", "another status"],
)
def test_an_amended_head_with_another_code_change_is_refused_naming_it_alone(
    then: list[dict[str, str | None]], now: list[dict[str, str | None]], capsys: pytest.CaptureFixture[str],
) -> None:
    assert hook("gh pr ready 3", amended(then, now)) == 2
    assert f"since the tester's pass at {SHA}: src/board.ts." in capsys.readouterr().err


def test_a_head_behind_the_tested_sha_compares_what_the_pr_changes() -> None:
    assert hook("gh pr ready 3", amended([CODE], [CODE], status="behind")) == 0


def test_a_tested_sha_that_is_an_ancestor_takes_the_one_compare() -> None:
    github = amended([], [], status="identical")
    github.compares = {f"{SHA}...abc": {"status": "identical", "files": []}}
    assert hook("gh pr ready 3", github) == 0


def test_a_pass_says_rebased_unchanged_beside_its_sha() -> None:
    body = f"<details><summary>Tried: ✅ passed, at {SHA}, rebased, unchanged, profile default</summary></details>"
    assert hook("gh pr ready 3", GitHub([check()], pr=pr("claude:review", "claude:ui", body=body))) == 0


def test_code_changed_since_the_pass_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    since = ["docs/guide.md", "src/board.ts", "tests/test_board.py"]
    assert hook("gh pr ready 3", GitHub([check()], pr=pr("claude:full"), since=since)) == 2
    err = capsys.readouterr().err
    assert f"since the tester's pass at {SHA}: src/board.ts, tests/test_board.py." in err
    assert "docs/guide.md" not in err
    assert "`tester-check`" in err
    assert "rebased, unchanged" in err


def test_a_rename_out_of_the_code_counts_as_code() -> None:
    assert hook("gh pr ready 3", GitHub([check()], pr=pr("claude:full"), since=["docs/old.md", "src/old.ts"])) == 2


def test_a_list_as_long_as_github_gives_is_never_taken_for_docs_alone(capsys: pytest.CaptureFixture[str]) -> None:
    since = [f"docs/{n}.md" for n in range(job_checks.COMPARE_FILES)]
    assert hook("gh pr ready 3", GitHub([check()], pr=pr("claude:full"), since=since)) == 2
    assert "300 files or more" in capsys.readouterr().err


def test_many_changed_paths_are_named_a_few(capsys: pytest.CaptureFixture[str]) -> None:
    since = [f"src/{n}.ts" for n in range(8)]
    assert hook("gh pr ready 3", GitHub([check()], pr=pr("claude:full"), since=since)) == 2
    assert "src/4.ts, …." in capsys.readouterr().err


@pytest.mark.parametrize("answer", [done(stderr="HTTP 404: No commit found", code=1), done("not json")])
def test_a_compare_it_cannot_read_is_a_refusal(answer: subprocess.CompletedProcess[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert hook("gh pr ready 3", GitHub([check()], pr=pr("claude:full"), since=answer)) == 2
    assert f"since the tester's pass at {SHA} could not be read" in capsys.readouterr().err


@pytest.mark.parametrize("answer", [done(stderr="HTTP 502", code=1), done(json.dumps({"labels": None}))])
def test_labels_it_cannot_read_are_a_refusal(answer: subprocess.CompletedProcess[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert hook("gh pr ready 3", GitHub([check()], pr=answer)) == 2
    assert "needs the tester's pass could not be read" in capsys.readouterr().err


def test_red_checks_are_said_before_a_missing_pass(capsys: pytest.CaptureFixture[str]) -> None:
    assert hook("gh pr ready 3", GitHub([check("lint", "fail")], pr=pr("claude:full", body=""))) == 2
    err = capsys.readouterr().err
    assert "failing checks" in err
    assert "Tried" not in err


def test_the_pass_is_read_from_the_linked_pr_it_names() -> None:
    github = GitHub([check()], pr=pr("claude:full"))
    assert hook("gh pr ready 4 -R o/other", github) == 0
    assert ("gh", "pr", "view", "4", "-R", "o/other", "--json", "labels,body,headRefOid,baseRefName") in github.calls
    assert ("gh", "api", f"repos/o/other/compare/{SHA}...abc") in [call[:3] for call in github.calls]


HEAD = "f" * 40
OLD = "e" * 40
BOT_ID = "77"
RUNS = "https://github.com/o/r/actions/runs"


def comment(body: str, user: str = BOT_ID, n: int = 1) -> str:
    return json.dumps({"user": int(user), "url": f"https://github.com/o/r/pull/3#issuecomment-{n}", "body": body})


def ask(sha: str = HEAD, runs: Sequence[str] = ("11",)) -> str:
    return f"<!-- claude:rerun-asked {sha} -->\nAsking. Runs: " + " ".join(f"{RUNS}/{each}" for each in runs)


class Rerun:
    """gh for --rerun and --rerun-asked, at the head HEAD."""

    def __init__(
        self,
        comments: Sequence[str] = (),
        runs: dict[str, dict[str, str]] | None = None,
        rerun_code: int = 0,
    ) -> None:
        self.comments, self.rerun_code = list(comments), rerun_code
        self.runs = runs if runs is not None else {"11": run_info()}
        self.calls: list[tuple[str, ...]] = []
        self.tokens: list[str | None] = []

    def __call__(self, *argv: str, token: str | None = None) -> subprocess.CompletedProcess[str]:  # noqa: PLR0911  (a fake that answers each gh call)
        self.calls.append(argv)
        if argv[:3] == ("gh", "pr", "checks"):
            return done(json.dumps([check("unit", "fail"), check("lint")]))
        if argv[:3] == ("gh", "pr", "view"):
            return done(HEAD + "\n")
        if argv[:3] == ("gh", "run", "rerun"):
            self.tokens.append(token)
            return done(stderr="HTTP 403" if self.rerun_code else "", code=self.rerun_code)
        if argv[:3] == ("gh", "run", "view"):
            return done(LOG)
        if argv[:2] == ("gh", "api") and "/comments?" in argv[2]:
            return done("\n".join(self.comments))
        if argv[:2] == ("gh", "api") and "/actions/runs/" in argv[2]:
            info = self.runs.get(argv[2].rsplit("/", 1)[-1])
            return done(stderr="HTTP 404", code=1) if info is None else done(json.dumps(info))
        if argv[:2] == ("gh", "api") and argv[-1].startswith("body="):
            return done()
        if argv[:2] == ("gh", "api"):
            return done("[]")
        raise AssertionError(argv)

    def posted(self) -> list[str]:
        return [call[-1].removeprefix("body=") for call in self.calls if call[-1].startswith("body=")]

    def reran(self) -> list[str]:
        return [call[3] for call in self.calls if call[:3] == ("gh", "run", "rerun")]


def run_info(sha: str = HEAD, event: str = "pull_request", conclusion: str = "failure") -> dict[str, str]:
    return {"head_sha": sha, "event": event, "conclusion": conclusion, "html_url": f"{RUNS}/11"}


def checks_main(github: Rerun, monkeypatch: pytest.MonkeyPatch, *argv: str) -> int:
    """Main, with the checks read once for each wait: test_job_checks's others time the wait."""
    read = job_checks.read
    monkeypatch.setattr(job_checks, "wait", lambda number, repo, env, run, **_: read(number, repo, env, run))
    return job_checks.main(list(argv), ENV, run=github)


def test_rerun_asks_once_and_reruns_nothing_itself(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    github = Rerun()
    assert checks_main(github, monkeypatch, "3", "--rerun") == 1
    assert github.reran() == []
    [body] = github.posted()
    assert body.startswith(f"<!-- claude:rerun-asked {HEAD} -->\n")
    assert "Tests / unit" in body and f"{RUNS}/11" in body
    out = capsys.readouterr().out
    assert "FAILED: Tests / unit" in out
    assert "`Status: stopped: the failed checks are rerun once`" in out


@pytest.mark.parametrize("mark", ["rerun-asked", "rerun-done"])
def test_rerun_asks_nothing_at_a_head_marked_already(
    mark: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    github = Rerun([comment(f"<!-- claude:{mark} {HEAD} -->\nRuns")])
    assert checks_main(github, monkeypatch, "3", "--rerun") == 1
    assert github.posted() == []
    assert "it is the owner's" in capsys.readouterr().out


def test_without_the_flag_nothing_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    github = Rerun()
    assert checks_main(github, monkeypatch, "3") == 1
    assert github.posted() == []


ASKED_ENV = ENV | {"CLAUDE_APP_BOT_ID": BOT_ID, "RERUN_TOKEN": "ghs_workflow"}


def test_the_rerun_job_reruns_what_the_bot_asked_at_the_head_with_its_own_token() -> None:
    github = Rerun([comment(ask())])
    assert job_checks.main(["--rerun-asked", "3"], ASKED_ENV, run=github) == 0
    assert ("gh", "run", "rerun", "11", "--failed", "-R", REPO) in github.calls
    assert github.tokens == ["ghs_workflow"]
    [body] = github.posted()
    assert body.startswith(f"<!-- claude:rerun-done {HEAD} -->\n") and f"{RUNS}/11" in body


@pytest.mark.parametrize(
    "info",
    [
        run_info(sha=OLD), run_info(event="push"), run_info(event="workflow_dispatch"), run_info(conclusion="success"),
        run_info(sha=OLD, conclusion="cancelled"), None,
    ],
)
def test_the_rerun_job_reruns_only_a_failed_pull_request_run_at_the_head(info: dict[str, str] | None) -> None:
    github = Rerun([comment(ask())], runs={} if info is None else {"11": info})
    assert job_checks.main(["--rerun-asked", "3"], ASKED_ENV, run=github) == 0
    assert github.reran() == []
    [body] = github.posted()
    assert "none could be" in body


@pytest.mark.parametrize(
    "comments",
    [
        [],
        [comment(ask(), user="5")],
        [comment(ask(sha=OLD))],
        [comment(ask()), comment(ask(), user="5", n=2)],
        [comment(ask()), comment(f"<!-- claude:rerun-done {HEAD} -->\nReran", n=2)],
    ],
)
def test_the_rerun_job_does_nothing_without_a_fresh_ask_of_the_bots(comments: list[str]) -> None:
    github = Rerun(comments)
    assert job_checks.main(["--rerun-asked", "3"], ASKED_ENV, run=github) == 0
    assert github.reran() == []
    assert github.posted() == []


@pytest.mark.parametrize("conclusion", ["cancelled", "timed_out"])
def test_the_rerun_job_reruns_a_run_cut_off_whole(conclusion: str) -> None:
    github = Rerun([comment(ask())], runs={"11": run_info(conclusion=conclusion)})
    assert job_checks.main(["--rerun-asked", "3"], ASKED_ENV, run=github) == 0
    assert ("gh", "run", "rerun", "11", "-R", REPO) in github.calls
    assert github.tokens == ["ghs_workflow"]


def redone(said: str, n: int = 2) -> str:
    return comment(f"<!-- claude:rerun-done {HEAD} -->\nReran the failed jobs at {HEAD[:7]}: {said}.", n=n)


def test_an_ask_that_reran_nothing_leaves_the_head_to_ask_again(monkeypatch: pytest.MonkeyPatch) -> None:
    github = Rerun([comment(ask()), redone("none could be")])
    assert checks_main(github, monkeypatch, "3", "--rerun") == 1
    [body] = github.posted()
    assert body.startswith(f"<!-- claude:rerun-asked {HEAD} -->\n")


@pytest.mark.parametrize(
    "comments",
    [
        [comment(ask()), redone(f"{RUNS}/11")],
        [comment(ask()), redone("none could be"), comment(ask(), n=3)],
        [comment(ask()), redone("none could be"), comment(ask(), n=3), redone(f"{RUNS}/11", n=4)],
    ],
    ids=["reran", "asked again, not answered", "reran on the second ask"],
)
def test_a_used_or_pending_rerun_is_not_asked_again(comments: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    github = Rerun(comments)
    assert checks_main(github, monkeypatch, "3", "--rerun") == 1
    assert github.posted() == []


def test_the_rerun_job_makes_an_ask_that_follows_one_that_reran_nothing() -> None:
    github = Rerun([comment(ask()), redone("none could be"), comment(ask(), n=3)])
    assert job_checks.main(["--rerun-asked", "3"], ASKED_ENV, run=github) == 0
    assert github.reran() == ["11"]


@pytest.mark.parametrize(("answered", "pending"), [(False, HEAD), (True, None)])
def test_waiting_is_for_the_newest_ask_until_it_is_answered(answered: bool, pending: str | None) -> None:
    comments = [comment(ask()), redone("none could be"), comment(ask(), n=3)]
    if answered:
        comments.append(redone("none could be", n=4))
    assert job_checks.rerun_pending("3", REPO, ENV, Rerun(comments)) == pending


def test_the_rerun_job_exits_0_when_a_rerun_fails(capsys: pytest.CaptureFixture[str]) -> None:
    github = Rerun([comment(ask())], rerun_code=1)
    assert job_checks.main(["--rerun-asked", "3"], ASKED_ENV, run=github) == 0
    assert "HTTP 403" in capsys.readouterr().out
    assert len(github.posted()) == 1


def test_the_rerun_job_exits_0_without_its_token(capsys: pytest.CaptureFixture[str]) -> None:
    github = Rerun([comment(ask())])
    assert job_checks.main(["--rerun-asked", "3"], ENV | {"CLAUDE_APP_BOT_ID": BOT_ID}, run=github) == 0
    assert github.reran() == []
    assert "RERUN_TOKEN" in capsys.readouterr().out


def test_ready_marks_a_pr_the_gate_lets_through() -> None:
    github = GitHub([check()])
    marked = []

    def run(*argv: str) -> subprocess.CompletedProcess[str]:
        if argv[:3] == ("gh", "pr", "ready"):
            marked.append(argv)
            return done()
        return github(*argv)

    clock = Clock()
    assert job_checks.ready("https://github.com/o/r/pull/3", ENV, run, clock, clock.sleep) == 0
    assert marked == [("gh", "pr", "ready", "3", "-R", REPO)]


def test_ready_waits_for_checks_still_running_before_the_gate(capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub([check(bucket="pending")], [check(bucket="pending")], [check()])
    marked = []

    def run(*argv: str) -> subprocess.CompletedProcess[str]:
        if argv[:3] == ("gh", "pr", "ready"):
            marked.append(argv)
            return done()
        return github(*argv)

    clock = Clock()
    assert job_checks.ready("https://github.com/o/r/pull/3", ENV, run, clock, clock.sleep) == 0
    assert marked == [("gh", "pr", "ready", "3", "-R", REPO)]
    assert clock.now >= job_checks.SETTLE
    assert capsys.readouterr().out == ""


def test_ready_exits_3_when_someone_asked_for_more() -> None:
    github = GitHub([check()], asked={"issues/comments": [{"user": 5, "body": "@claude also this", "at": "2026-11-12T05:00:00Z"}]})
    clock = Clock()
    code = job_checks.ready("https://github.com/o/r/pull/3", ENV, github, clock, clock.sleep)
    assert code == job_checks.ASKED_EXIT


def test_ready_prints_the_gates_reason_without_the_leads_advice(capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub([check("lint", "fail")])
    clock = Clock()
    assert job_checks.ready("https://github.com/o/r/pull/3", ENV, github, clock, clock.sleep) == 1
    out = capsys.readouterr().out
    assert out == "o/r#3 has failing checks: Tests / lint.\n"
    assert not [call for call in github.calls if call[:3] == ("gh", "pr", "ready")]


class Pulls(Rerun):
    """Rerun's gh over several PRs of the repository, each with its own comments."""

    def __init__(self, threads: dict[str, Sequence[str] | subprocess.CompletedProcess[str]], users: dict[str, str]) -> None:
        super().__init__()
        self.threads, self.users = threads, users

    @override
    def __call__(self, *argv: str, token: str | None = None) -> subprocess.CompletedProcess[str]:
        if argv[:2] == ("gh", "api") and argv[2].startswith("repos/o/r/pulls?"):
            self.calls.append(argv)
            return done("".join(f"{number}\t{user}\n" for number, user in self.users.items()))
        if argv[:2] == ("gh", "api") and "/comments?" in argv[2]:
            self.calls.append(argv)
            thread = self.threads[argv[2].split("/")[4]]
            if isinstance(thread, subprocess.CompletedProcess):
                return cast("subprocess.CompletedProcess[str]", thread)
            return done("\n".join(thread))
        return super().__call__(*argv, token=token)


def test_the_rerun_job_with_no_number_reruns_each_bot_pr_asked_at_its_head() -> None:
    github = Pulls({"3": [comment(ask())], "4": [comment("a review")]}, {"3": BOT_ID, "4": BOT_ID, "5": "5"})
    assert job_checks.main(["--rerun-asked"], ASKED_ENV, run=github) == 0
    assert github.reran() == ["11"]
    [body] = github.posted()
    assert body.startswith(f"<!-- claude:rerun-done {HEAD} -->")
    assert [call[2] for call in github.calls if call[-1].startswith("body=")] == ["repos/o/r/issues/3/comments"]
    assert not [call for call in github.calls if "issues/5/" in call[2]]


def test_the_rerun_job_goes_on_past_a_pr_it_cannot_read(capsys: pytest.CaptureFixture[str]) -> None:
    github = Pulls({"3": done(stderr="HTTP 502", code=1), "4": [comment(ask())]}, {"3": BOT_ID, "4": BOT_ID})
    assert job_checks.main(["--rerun-asked"], ASKED_ENV, run=github) == 0
    assert "#3 could not be read" in capsys.readouterr().out
    assert github.reran() == ["11"]


class Marked(Rerun):
    """Rerun's gh where the rerun job marks its rerun done after `after` seconds of the clock."""

    def __init__(self, clock: Clock, after: float | None) -> None:
        super().__init__([comment(ask())])
        self.clock, self.after = clock, after

    @override
    def __call__(self, *argv: str, token: str | None = None) -> subprocess.CompletedProcess[str]:
        made = self.after is not None and self.clock.now >= self.after
        if argv[:2] == ("gh", "api") and "/comments?" in argv[2] and made:
            self.calls.append(argv)
            return done("\n".join([comment(ask()), comment(f"<!-- claude:rerun-done {HEAD} -->\nReran", n=2)]))
        if argv[:3] == ("gh", "pr", "checks") and made:
            self.calls.append(argv)
            return done(json.dumps([check("unit"), check("lint")]))
        return super().__call__(*argv, token=token)


def test_waiting_waits_for_a_rerun_asked_at_the_head_and_reads_its_checks(capsys: pytest.CaptureFixture[str]) -> None:
    clock = Clock()
    checks = job_checks.wait("3", REPO, ENV, Marked(clock, after=120), clock, clock.sleep)
    assert [each["bucket"] for each in checks] == ["pass", "pass"]
    assert clock.now >= 120 + job_checks.SETTLE
    assert "was not made" not in capsys.readouterr().out


def test_waiting_for_a_rerun_never_made_says_so_at_the_limit(capsys: pytest.CaptureFixture[str]) -> None:
    clock = Clock()
    checks = job_checks.wait("3", REPO, ENV, Marked(clock, after=None), clock, clock.sleep)
    assert [each["bucket"] for each in checks] == ["fail", "pass"]
    assert clock.now >= job_checks.LIMIT
    assert f"The rerun asked for at {HEAD[:7]} was not made" in capsys.readouterr().out
