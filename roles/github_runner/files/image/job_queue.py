#!/usr/bin/python3 -I
"""Hold new work while the repository's runners are full, and start the
next thing when one is free, for the workflow's steps.

    claude-job-queue gate | next

With many issues labelled at once, every issue got its first job and a
draft PR before any PR was finished, and each merge sent the others to a
rebase. So the number of the bot's drafts in work is capped at the
repository's work runners, CLAUDE_WORK_RUNNERS, and what comes past the
cap waits its turn.

What holds a place is what a job is on or will be resumed by itself.
In work is the number of the bot's open draft PRs whose Progress says
Status: working and which have a job on them: one updated within
STARTING_MINUTES, or with a run under its title or its issue's queued or
in progress. A
working draft whose run has finished holds nothing, however its Progress
reads, so a job that died without setting it back is not counted for
long. With the runs unreadable, a working draft counts until it is stale
(STALE_MINUTES untouched). A draft labelled <bot>:waiting
is in work for WAITING_DAYS, longer than any usage limit lasts:
claude-job-retry starts it again by itself, and one it has not started by
then counts as stopped too. What was started in the last STARTING_MINUTES
and has no PR yet counts: an open issue with a working label, not queued,
with no PR of the bot's, updated since.

A stopped draft with rounds left holds a place too, or one just continued:
the bot can still finish it, and a new issue started beside it leaves it
unfinished. One that used its ROUNDS holds nothing, whether or not it has
been turned to asked yet, and neither does an asked draft, which waits for
the owner, or a ready, merged or closed PR.

- gate, the claude job's first step after the level: on an issues event
  whose label is a working level, or on an issue_comment carrying the
  next-part mark, for an issue with no open PR of the bot's, when in work
  is at the cap or over, it labels the issue
  <bot>:queued and writes queued=true to $GITHUB_OUTPUT, and the job's
  later steps do not run. Any other event passes: a comment continues work
  that exists, and is never held. Two issues labelled in the same second
  may both pass; the cap is soft.
- next, the claude job's last step and the scheduled sweep's: while in
  work, the stopped drafts not counted, is under the cap, it starts one
  thing and counts it, in this order: a stale working draft, then the
  stopped drafts, oldest opened first, each through `claude-job-finish
  go-on`, which comments a marked "@<bot> continue", or, for a draft that
  stopped moving or used its ROUNDS, turns it to asked with its note to the
  owner. So a draft that never finishes ends at asked. A stopped draft
  labelled <bot>:waiting keeps its place and is claude-job-retry's. Then the
  queued issues, by the earliest of CLAUDE_PRIORITY_LABELS they carry,
  then by when they were queued: the label comes off and a marked
  "@<bot> continue" starts the issue at its labels' level.

A job that fails before it has a runner, as in a GitHub Actions incident,
runs none of the steps that would try again. So next first puts back in the
queue each open issue with a working label whose start never ran: one with
no PR of the bot's, open or closed, whose last word is the queue's own
start, or which was labelled after its last comment, and whose run's claude
job failed or was cancelled with no runner and no steps, with no later run
of it that ran or still may. A run still queued or in progress leaves the
issue alone. It keeps the time it was first queued, and says so in a marked
comment; after UNRUN_STARTS such starts since someone on the allow-list
last commented, it comments with the runs' links instead and leaves the
issue to them. For a draft whose last continue never ran, go-on is told
--unrun. Runs are found by their title, the issue's or PR's.

With CLAUDE_WORK_RUNNERS unset or 0 it does nothing, so a repository whose
runners know nothing of the cap sees no change.

It reads from the environment: GITHUB_REPOSITORY, CLAUDE_BOT,
CLAUDE_APP_BOT_ID, CLAUDE_ALLOWED_IDS, CLAUDE_WORK_RUNNERS and
CLAUDE_PRIORITY_LABELS (label names, the most urgent first, comma
separated), for gate GITHUB_EVENT_NAME, GITHUB_EVENT_PATH and
GITHUB_OUTPUT, and for next GITHUB_RUN_ID, and GITHUB_SERVER_URL when set.
gh finds its token in GH_TOKEN, which needs Actions: read for the runs.

Standard library only, on the image's python3.
"""

import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass

# The bot's name, the consumer's: what a comment mentions to start a job,
# and what the labels and the workflow's own marks begin with. The runner's
# unit sets it. Letters, digits and dashes only, since it goes into patterns.
BOT = os.environ.get("CLAUDE_BOT") or "claude"
if not re.fullmatch(r"[A-Za-z0-9-]+", BOT):
    raise SystemExit(f"CLAUDE_BOT is not a name: {BOT!r}")

QUEUED = f"{BOT}:queued"
WAITING = f"{BOT}:waiting"
# The labels that start work, as the workflow triggers on them; <bot>:plan
# starts a plan, which opens no PR and is never held.
WORKING = {BOT, f"{BOT}:review", f"{BOT}:full"}
# claude-job-finish's mark, so that its ROUNDS count bounds these too, and
# this script's own for an issue it takes from the queue.
CONTINUE = f"<!-- {BOT}:auto-continue -->"
# The mark of the next part of an issue done in parts, which starts a new draft.
NEXT_PART = f"<!-- {BOT}:auto-next"
FROM_QUEUE = f"<!-- {BOT}:auto-queue -->"
# What a requeue of a start that never ran leaves: when the issue was first
# queued, and the run that never ran. And what the last such comment says
# instead, once the queue gives the issue up.
REQUEUED = re.compile(rf"<!-- {re.escape(BOT)}:auto-requeue since=([0-9TZ:+.-]*) run=(\d+) -->")
UNSTARTED = f"<!-- {BOT}:auto-unstarted -->"
UNRUN_STARTS = 3
# How claude-job-report's cost comment begins. On a PR's first job it is
# made just after the continue, so it is nobody's last word.
COST = "<!-- job-cost"
# The shared workflow's job that does the work, and the one it waits for; a
# called workflow's job is named "<caller's job> / <its own>".
WORK_JOB = "claude"
FIRST_JOB = "work"
# How long before a comment or a label its run may be said to have started.
RUN_SLACK = 60
# How long a start may take to be listed as a run, and how far back the runs
# of a start still waiting for a runner may be.
LISTED_SECONDS = 120
RUNS_HOURS = 48
# claude-job-finish's, which decides each continue.
ROUNDS = 12
# A waiting draft's longest: a usage limit resets within a week.
WAITING_DAYS = 8
# Longer than any job, its parts included, so a working draft untouched
# for this long has no job left on it.
STALE_MINUTES = 150
# How long a job takes to open its draft, or to set a continued one back
# to working: an issue or draft started within this is in work already, or
# a second next in that time would start more than the cap.
STARTING_MINUTES = 30
STATUS = re.compile(r"Status: (working|stopped|asked|done)\b")
# What a PR's first line says of its issue: it closes it, or is a part of it.
ISSUE = re.compile(r"\A\s*(?:Closes|Part \d+/\d+ of|Part of) #(\d+)\b", re.IGNORECASE)

# What runs a command and gives its output, sh or a test's stand-in, and
# the environment the steps hand over.
Run = Callable[..., str]
Env = Mapping[str, str]


def sh(*argv: str) -> str:
    """Run a command and give what it printed; a failure raises."""
    return subprocess.run(argv, check=True, capture_output=True, text=True).stdout.strip()


@dataclass(frozen=True)
class Pull:
    """One of the bot's open PRs, as much of it as the queue reads."""

    number: int
    draft: bool
    status: str
    issue: int | None
    opened: str
    updated: float
    labels: frozenset[str]
    title: str = ""


def cap(env: Env) -> int:
    """The repository's work runners, or 0 when the cap is off."""
    try:
        return max(int(env.get("CLAUDE_WORK_RUNNERS") or 0), 0)
    except ValueError:
        return 0


def stamp(text: str) -> float:
    """A GitHub time as seconds since the epoch."""
    return dt.datetime.fromisoformat(text).timestamp()


def pulls(run: Run, env: Env) -> list[Pull]:
    """The bot's open PRs, drafts and ready ones."""
    lines = run(
        "gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/pulls?state=open&per_page=100", "--paginate",
        "--jq", ".[] | {number, title, draft, body, created_at, updated_at, user: (.user.id | tostring), "
        "labels: [.labels[].name]} | tojson",
    )
    found = []
    for line in lines.splitlines():
        if not line:
            continue
        pr = json.loads(line)
        if pr["user"] != env["CLAUDE_APP_BOT_ID"]:
            continue
        body = pr.get("body") or ""
        status = STATUS.search(body)
        issue = ISSUE.search(body)
        found.append(Pull(
            number=int(pr["number"]), draft=bool(pr["draft"]), status=status.group(1) if status else "",
            issue=int(issue.group(1)) if issue else None, opened=pr["created_at"], updated=stamp(pr["updated_at"]),
            labels=frozenset(pr.get("labels") or ()), title=pr.get("title") or "",
        ))
    return found


def waiting(pr: Pull, now: float) -> bool:
    """Whether claude-job-retry is still to start it."""
    return WAITING in pr.labels and now - pr.updated <= WAITING_DAYS * 24 * 60 * 60


def stale(pr: Pull, now: float) -> bool:
    """A working draft whose job died: untouched for STALE_MINUTES, and not
    waiting for a usage limit to reset.
    """
    return not waiting(pr, now) and now - pr.updated > STALE_MINUTES * 60


def left(pr: Pull, now: float) -> bool:
    """A draft with work left that no job is on."""
    return pr.draft and (pr.status == "stopped" or (pr.status == "working" and stale(pr, now)))


def draft_runs(run: Run, env: Env, now: float) -> list[dict[str, object]] | None:
    """The workflow's runs a draft's job could be on, or None when they cannot be read."""
    try:
        return runs_since(run, env, now - RUNS_HOURS * 60 * 60)
    except (KeyError, ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"::warning::Could not tell which drafts are being worked on: {error}")
        return None


def issue_title(run: Run, env: Env, number: int) -> str:
    """The title of an issue, or '' when it cannot be read. A job started
    from the issue runs under that title until its draft's first job does.
    """
    try:
        return run("gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/issues/{number}", "--jq", ".title").strip()
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"::warning::#{number}: could not read its title: {error}")
        return ""


def running(pr: Pull, runs: list[dict[str, object]] | None, now: float, titles: frozenset[str]) -> bool:
    """Whether a working draft has a job on it: set just now, or with a run
    under its title or its issue's queued or in progress. A draft whose run
    has finished holds nothing, however its Progress reads. When the runs
    cannot be read, only the STALE_MINUTES rule is left.
    """
    if waiting(pr, now) or now - pr.updated <= STARTING_MINUTES * 60:
        return True
    if runs is None:
        return not stale(pr, now)
    return any(each["title"] in titles and each["status"] != "completed" for each in runs)


def busy(run: Run, env: Env, prs: list[Pull], now: float) -> set[int]:
    """The numbers of the bot's drafts a job is on, or goes on by itself."""
    drafts = [pr for pr in prs if pr.draft and pr.status == "working"]
    if not drafts:
        return set()
    runs = draft_runs(run, env, now)
    found = set()
    for pr in drafts:
        titles = {pr.title} | ({issue_title(run, env, pr.issue)} if pr.issue is not None else set())
        if running(pr, runs, now, frozenset(titles - {""})):
            found.add(pr.number)
    return found


def starts_part(event: dict[str, object]) -> bool:
    """Whether a new comment on an issue is the bot's mark for the next part
    of an issue done in parts: that starts a new draft, unlike a continue.
    """
    comment = event.get("comment")
    body = comment.get("body") if isinstance(comment, dict) else None
    return event.get("action") == "created" and NEXT_PART in str(body or "")


def wanted(env: Env, event: dict[str, object]) -> bool:
    """Whether the event starts new work the gate may hold: a working label
    on an issue, or the next part of one, which only the bot's own comment
    on an issue still carrying a working label may do.
    """
    if env.get("GITHUB_EVENT_NAME") == "issues":
        label = event.get("label")
        name = label.get("name", "") if isinstance(label, dict) else ""
        return event.get("action") == "labeled" and str(name) in WORKING
    if env.get("GITHUB_EVENT_NAME") != "issue_comment" or not starts_part(event):
        return False
    comment = event.get("comment")
    user = comment.get("user") if isinstance(comment, dict) else None
    author = str(user.get("id", "")) if isinstance(user, dict) else ""
    issue = event.get("issue")
    labels = issue.get("labels") if isinstance(issue, dict) else None
    names = {str(each.get("name", "")) for each in labels if isinstance(each, dict)} if isinstance(labels, list) else set()
    return author == env.get("CLAUDE_APP_BOT_ID") and bool(names & WORKING)


def gate(run: Run, env: Env, now: float) -> int:
    """Hold a newly labelled issue, or the next part of one, while the runners are full."""
    limit = cap(env)
    if not limit:
        return 0
    with open(env["GITHUB_EVENT_PATH"]) as event_file:
        event = json.load(event_file)
    issue = event.get("issue") or {}
    if "pull_request" in issue or not wanted(env, event):
        return 0
    number = int(issue["number"])
    prs = pulls(run, env)
    if any(pr.issue == number for pr in prs):
        return 0
    working = busy(run, env, prs, now)
    held = len(working) + starting(run, env, prs, now, but=number)
    held += sum(1 for pr in prs if left(pr, now) and pr.number not in working and resumable(run, env, pr, now))
    if held < limit:
        return 0
    run("gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/issues/{number}/labels", "-f", f"labels[]={QUEUED}")
    with open(env["GITHUB_OUTPUT"], "a") as output_file:
        output_file.write("queued=true\n")
    print(f"#{number}: queued, {held} of {limit} in work")
    return 0


def thread(run: Run, env: Env, number: int) -> list[tuple[str, bool, float]]:
    """A draft's comments, oldest first: each author's id, whether it is a
    marked continue, and when it was made. The bot's cost comment is left
    out.
    """
    lines = run(
        "gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/issues/{number}/comments", "--paginate",
        "--jq", f'.[] | [(.user.id | tostring), (.body | contains("{CONTINUE}")), .created_at, (.body | startswith("{COST}"))] | tojson',
    )
    found = []
    for line in lines.splitlines():
        if line:
            user, marked, made, cost = json.loads(line)
            if not (cost and str(user) == env["CLAUDE_APP_BOT_ID"]):
                found.append((str(user), bool(marked), stamp(made)))
    return found


def rounds(env: Env, comments: list[tuple[str, bool, float]]) -> int:
    """The marked continues since someone on the allow-list last commented,
    as claude-job-finish counts them.
    """
    allowed = {str(each) for each in json.loads(env["CLAUDE_ALLOWED_IDS"])}
    count = 0
    for user, marked, _ in comments:
        if user in allowed:
            count = 0
        elif user == env["CLAUDE_APP_BOT_ID"] and marked:
            count += 1
    return count


def continued(env: Env, comments: list[tuple[str, bool, float]], now: float) -> bool:
    """Whether the last comment is the bot's marked continue, made within
    STARTING_MINUTES: its job has yet to set the draft to working.
    """
    if not comments:
        return False
    user, marked, made = comments[-1]
    return user == env["CLAUDE_APP_BOT_ID"] and marked and now - made < STARTING_MINUTES * 60


def resumable(run: Run, env: Env, pr: Pull, now: float) -> bool:
    """Whether a draft with work left goes on by itself: waiting, just
    continued, or with rounds left.
    """
    if waiting(pr, now):
        return True
    comments = thread(run, env, pr.number)
    return continued(env, comments, now) or rounds(env, comments) < ROUNDS


def on_its_way(run: Run, env: Env, issue: tuple[int, str], runs: list[dict[str, object]], now: float) -> bool:
    """Whether a run of the issue is queued or in progress, this one left
    out, or its start is too new to be listed. An issue none of whose runs
    are listed under its title cannot be read, and holds.
    """
    number, title = issue
    mine = [each for each in runs if each["title"] == title]
    if not mine:
        return True
    own = int(env["GITHUB_RUN_ID"])
    if any(each["status"] != "completed" and each["id"] != own for each in mine):
        return True
    started = start_of(run, env, number, notes(run, env, number))
    if not started or now - stamp(started) >= LISTED_SECONDS:
        return False
    return not any(stamp(str(each["created"])) >= stamp(started) - RUN_SLACK for each in mine)


def starting(run: Run, env: Env, prs: list[Pull], now: float, but: int = 0) -> int:
    """The issues touched in the last STARTING_MINUTES that a job is still to
    open a PR for, but the one named: those with a run queued or in
    progress. When the runs cannot be read, every one of them.
    """
    since = dt.datetime.fromtimestamp(now - STARTING_MINUTES * 60, dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = run(
        "gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/issues?state=open&since={since}&per_page=100",
        "--paginate", "--jq", ".[] | select(.pull_request | not) | {number, title, labels: [.labels[].name]} | tojson",
    )
    claimed = {pr.issue for pr in prs} | {but}
    found = []
    for line in lines.splitlines():
        if line:
            issue = json.loads(line)
            names = set(issue["labels"])
            if names & WORKING and QUEUED not in names and int(issue["number"]) not in claimed:
                found.append((int(issue["number"]), str(issue.get("title") or "")))
    if not found:
        return 0
    try:
        runs = runs_since(run, env, now - RUNS_HOURS * 60 * 60)
        return sum(on_its_way(run, env, issue, runs, now) for issue in found)
    except (KeyError, ValueError, subprocess.CalledProcessError) as error:
        print(f"::warning::Could not tell which starts have finished: {error}")
        return len(found)


def priorities(env: Env) -> list[str]:
    """CLAUDE_PRIORITY_LABELS, the most urgent first."""
    return [name.strip() for name in env.get("CLAUDE_PRIORITY_LABELS", "").split(",") if name.strip()]


def notes(run: Run, env: Env, number: int) -> list[tuple[str, str, str]]:
    """An issue's comments, oldest first: each author's id, body and time."""
    lines = run(
        "gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/issues/{number}/comments?per_page=100", "--paginate",
        "--jq", ".[] | [(.user.id | tostring), .body, .created_at] | tojson",
    )
    found = []
    for line in lines.splitlines():
        if line:
            user, body, made = json.loads(line)
            found.append((str(user), str(body or ""), str(made)))
    return found


def starts(body: str) -> bool:
    """Whether a comment of the bot's starts a job, as the workflow reads it."""
    return body.startswith(f"@{BOT}") and f"<!-- {BOT}:auto-" in body


def requeues(env: Env, comments: list[tuple[str, str, str]]) -> list[tuple[str, int]]:
    """The bot's requeues since someone on the allow-list last commented,
    each the time the issue was first queued and the run that never ran.
    """
    allowed = {str(each) for each in json.loads(env["CLAUDE_ALLOWED_IDS"])}
    found: list[tuple[str, int]] = []
    for user, body, _ in comments:
        mark = REQUEUED.search(body)
        if user in allowed:
            found = []
        elif user == env["CLAUDE_APP_BOT_ID"] and mark:
            found.append((mark[1], int(mark[2])))
        elif user == env["CLAUDE_APP_BOT_ID"] and not starts(body):
            # A job's own word: one ran, so what never did is not in a row.
            found = []
    return found


def labelled_at(run: Run, env: Env, number: int, labels: set[str]) -> str:
    """When one of the labels last went on the issue, or '' when none did."""
    lines = run(
        "gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/issues/{number}/events", "--paginate",
        "--jq", '.[] | select(.event == "labeled") | [.label.name, .created_at] | tojson',
    )
    times = [made for name, made in (json.loads(line) for line in lines.splitlines() if line) if name in labels]
    return str(times[-1]) if times else ""


def queued_at(run: Run, env: Env, number: int) -> str:
    """Where the issue stands in the queue, as a time GitHub writes: when
    the queued label last went on it, or, just requeued, when it was first.
    """
    comments = notes(run, env, number)
    if comments and comments[-1][0] == env["CLAUDE_APP_BOT_ID"] and (mark := REQUEUED.search(comments[-1][1])):
        return str(mark[1])
    lines = run(
        "gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/issues/{number}/events", "--paginate",
        "--jq", f'.[] | select(.event == "labeled" and .label.name == "{QUEUED}") | .created_at',
    )
    times = lines.split()
    return times[-1] if times else ""


def queue(run: Run, env: Env) -> list[int]:
    """The queued issues, in the order they start."""
    lines = run(
        "gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/issues?state=open&labels={QUEUED}&per_page=100",
        "--paginate", "--jq", ".[] | select(.pull_request | not) | {number, labels: [.labels[].name]} | tojson",
    )
    order = priorities(env)
    keyed = []
    for line in lines.splitlines():
        if not line:
            continue
        issue = json.loads(line)
        names = set(issue["labels"])
        rank = min((order.index(name) for name in names if name in order), default=len(order))
        keyed.append((rank, queued_at(run, env, int(issue["number"])), int(issue["number"])))
    return [number for _, _, number in sorted(keyed)]


def comment(run: Run, env: Env, number: int, body: str) -> None:
    """Comment on an issue or PR, as the App's bot."""
    run("gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/issues/{number}/comments", "-f", f"body={body}")


def never_ran(job: dict[str, object]) -> bool:
    """Whether a finished job failed or was cancelled before it had a runner."""
    return job["conclusion"] in ("failure", "cancelled") and not job["runner_name"] and not job["steps"]


def work_jobs(run: Run, env: Env, run_id: int) -> list[dict[str, object]]:
    """A run's jobs that do the work, but for those its event skipped; when
    the job they wait for never had a runner, that one.
    """
    lines = run(
        "gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/actions/runs/{run_id}/jobs?per_page=100", "--paginate",
        "--jq", ".jobs[] | {name, conclusion, runner_name, steps: (.steps | length)} | tojson",
    )
    jobs = [json.loads(line) for line in lines.splitlines() if line]
    ran = {job["name"].split(" / ")[-1]: job for job in jobs if job["conclusion"] != "skipped"}
    if WORK_JOB in ran:
        return [ran[WORK_JOB]]
    return [ran[FIRST_JOB]] if FIRST_JOB in ran and never_ran(ran[FIRST_JOB]) else []


def runs_since(run: Run, env: Env, since: float) -> list[dict[str, object]]:
    """The runs of this workflow made from since on that a start could be."""
    repo = env["GITHUB_REPOSITORY"]
    workflow = run("gh", "api", f"repos/{repo}/actions/runs/{env['GITHUB_RUN_ID']}", "--jq", ".workflow_id")
    after = dt.datetime.fromtimestamp(since, dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = run(
        "gh", "api", f"repos/{repo}/actions/workflows/{int(workflow)}/runs?per_page=100&created=%3E%3D{after}",
        "--paginate", "--jq", '.workflow_runs[] | select(.event != "push" and .event != "schedule") '
        "| {id, status, title: .display_title, created: .created_at} | tojson",
    )
    return [json.loads(line) for line in lines.splitlines() if line]


def unrun(run: Run, env: Env, title: str, since: float) -> int | None:
    """The run that was to work on what has this title, from since on, but
    never had a runner; None when there is none, or when any run of it
    since then ran or still may.
    """
    found = None
    for each in runs_since(run, env, since - RUN_SLACK):
        if each["title"] != title:
            continue
        if each["status"] != "completed":
            return None
        jobs = work_jobs(run, env, int(str(each["id"])))
        if not all(never_ran(job) for job in jobs):
            return None
        if jobs and found is None:
            found = int(str(each["id"]))
    return found


def has_pr(run: Run, env: Env, number: int) -> bool:
    """Whether the bot ever opened a PR for the issue, merged or closed ones included."""
    lines = run(
        "gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/pulls?state=all&per_page=100", "--paginate",
        "--jq", f'.[] | select((.user.id | tostring) == "{int(env["CLAUDE_APP_BOT_ID"])}") | .body | tojson',
    )
    found = (ISSUE.search(json.loads(line) or "") for line in lines.splitlines() if line)
    return any(match and int(match[1]) == number for match in found)


def start_of(run: Run, env: Env, number: int, comments: list[tuple[str, str, str]]) -> str:
    """When the start that is still the issue's last word was made: a
    comment of the bot's that starts a job, the queue's among them, or a
    working label put on after every comment; '' when anything else was
    said since.
    """
    labelled = labelled_at(run, env, number, WORKING)
    if not labelled:
        return ""
    if comments and stamp(comments[-1][2]) >= stamp(labelled):
        user, body, made = comments[-1]
        return made if user == env["CLAUDE_APP_BOT_ID"] and starts(body) else ""
    return labelled


def requeue(run: Run, env: Env, number: int, title: str) -> None:
    """Put an issue whose start never ran back in the queue, or post its
    start comment again when it was no queue's, or, at the
    UNRUN_STARTS-th such start, say so and leave it.
    """
    comments = notes(run, env, number)
    started = start_of(run, env, number, comments)
    if not started:
        return
    run_id = unrun(run, env, title, stamp(started))
    if run_id is None or has_pr(run, env, number):
        return
    earlier = requeues(env, comments)
    if len(earlier) >= UNRUN_STARTS - 1:
        server = env.get("GITHUB_SERVER_URL") or "https://github.com"
        runs = [*(each for _, each in earlier), run_id]
        links = ", ".join(f"[{each}]({server}/{env['GITHUB_REPOSITORY']}/actions/runs/{each})" for each in runs)
        comment(run, env, number, (
            f"{UNSTARTED}\nThis issue could not be started: {len(runs)} runs in a row failed before they had a "
            f"runner ({links}). It waits for you: comment `@{BOT} continue` to try again."
        ))
        print(f"#{number}: its start never ran {len(runs)} times, left to the owner")
        return
    said = comments[-1][1] if comments and comments[-1][2] == started else ""
    queued = labelled_at(run, env, number, {QUEUED}) if FROM_QUEUE in said else ""
    since = earlier[-1][0] if earlier else queued or started
    mark = f"<!-- {BOT}:auto-requeue since={since} run={run_id} -->"
    if said and FROM_QUEUE not in said:
        # A start that went past the queue, as a flaky test's does, goes
        # past it again.
        comment(run, env, number, f"{REQUEUED.sub('', said).rstrip()}\n{mark}")
        print(f"#{number}: its start never ran, started again")
        return
    # The label first: the comment alone would end the search for this start.
    run("gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/issues/{number}/labels", "-f", f"labels[]={QUEUED}")
    comment(run, env, number, (
        f"{mark}\nThe run that was to start this failed before it "
        f"had a runner, so it is back in the queue. To stop it, remove its working label and `{QUEUED}`."
    ))
    print(f"#{number}: its start never ran, queued again")


def requeue_lost(run: Run, env: Env, prs: list[Pull]) -> None:
    """Requeue the starts that never ran. One it cannot read is a warning."""
    lines = run(
        "gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/issues?state=open&per_page=100", "--paginate",
        "--jq", ".[] | select(.pull_request | not) | {number, title, labels: [.labels[].name]} | tojson",
    )
    claimed = {pr.issue for pr in prs}
    for issue in (json.loads(line) for line in lines.splitlines() if line):
        names = set(issue["labels"])
        if not names & WORKING or names & {QUEUED, WAITING} or int(issue["number"]) in claimed:
            continue
        try:
            requeue(run, env, int(issue["number"]), issue["title"])
        except (KeyError, ValueError, subprocess.CalledProcessError) as error:
            print(f"::warning::#{issue['number']}: could not tell whether its start ran: {error}")


def last_continue_unrun(run: Run, env: Env, pr: Pull, comments: list[tuple[str, bool, float]]) -> bool:
    """Whether the PR's last comment is a continue whose run never had a
    runner. What cannot be read ran.
    """
    if not comments or comments[-1][:2] != (env["CLAUDE_APP_BOT_ID"], True):
        return False
    try:
        return unrun(run, env, pr.title, comments[-1][2]) is not None
    except (KeyError, ValueError, subprocess.CalledProcessError) as error:
        print(f"::warning::#{pr.number}: could not tell whether its last continue ran: {error}")
        return False


def go_on(run: Run, env: Env, pr: Pull, why: str, now: float) -> bool:
    """Continue a draft, unless it was just continued, or claude-job-finish
    hands it to the owner. Whether it takes a place: continued now or just
    before.
    """
    comments = thread(run, env, pr.number)
    if continued(env, comments, now):
        print(f"#{pr.number}: continued already, starting")
        return True
    if WAITING in pr.labels:
        # Waited past any limit's reset, so the sweep is not coming for it.
        run("gh", "api", "--method", "DELETE", f"repos/{env['GITHUB_REPOSITORY']}/issues/{pr.number}/labels/{WAITING}")
    flags = ["--unrun"] if last_continue_unrun(run, env, pr, comments) else []
    said = run("claude-job-finish", "go-on", str(pr.number), why, *flags).splitlines()
    print(f"#{pr.number}: {said[-1] if said else 'nothing said'}")
    return said[-1:] == ["continued"]


def start(run: Run, env: Env, number: int) -> None:
    """Take an issue off the queue and start it at its labels' level."""
    run("gh", "api", "--method", "DELETE", f"repos/{env['GITHUB_REPOSITORY']}/issues/{number}/labels/{QUEUED}")
    body = f"@{BOT} continue\n\n{FROM_QUEUE}\nA runner is free, so this issue's turn has come."
    comment(run, env, number, body)
    print(f"#{number}: started from the queue")


def resume_drafts(run: Run, env: Env, prs: list[Pull], free: int, now: float) -> int:
    """Continue the drafts left with work, the stale ones first, while there
    are free places; the places still free.
    """
    drafts = sorted((pr for pr in prs if pr.draft), key=lambda pr: pr.opened)
    candidates = [(pr, "Its job ended with the host") for pr in drafts if pr.status == "working" and stale(pr, now)]
    candidates += [(pr, "It stopped with work left") for pr in drafts if pr.status == "stopped"]
    for pr, why in candidates:
        if free <= 0:
            break
        if waiting(pr, now):
            free -= 1
            continue
        try:
            if go_on(run, env, pr, why, now):
                free -= 1
        except (KeyError, ValueError, subprocess.CalledProcessError) as error:
            print(f"::warning::#{pr.number}: {error}")
    return free


def next_(run: Run, env: Env, now: float) -> int:
    """Requeue the starts that never ran, then fill the free places: stale
    drafts, then stopped ones, then the queue. A place it cannot fill is a warning: the next job's step or the sweep
    fills it.
    """
    limit = cap(env)
    if not limit:
        return 0
    prs = pulls(run, env)
    requeue_lost(run, env, prs)
    working = busy(run, env, prs, now)
    free = limit - len(working) - starting(run, env, prs, now)
    if free <= 0:
        print(f"{limit - free} of {limit} in work, nothing started")
        return 0
    free = resume_drafts(run, env, [pr for pr in prs if pr.number not in working], free, now)
    if free > 0:
        for number in queue(run, env)[:free]:
            try:
                start(run, env, number)
            except (KeyError, ValueError, subprocess.CalledProcessError) as error:
                print(f"::warning::#{number}: {error}")
    return 0


def main(argv: list[str], env: Env, run: Run = sh, now: float | None = None) -> int:
    """Run the command named, gate or next; anything else gets the usage and 2."""
    now = time.time() if now is None else now
    command = argv[1] if len(argv) > 1 else ""
    try:
        if command == "gate":
            return gate(run, env, now)
        if command == "next":
            return next_(run, env, now)
    except (KeyError, ValueError, OSError, subprocess.CalledProcessError) as error:
        # The cap is soft: a gate that cannot read lets the job run, and a
        # place next could not fill the next job's step or the sweep fills.
        # Either is the job's first or last step, whose failure would turn
        # work that went well red.
        print(f"::warning::{error}")
        return 0
    print("usage: claude-job-queue gate | next", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv, os.environ))
