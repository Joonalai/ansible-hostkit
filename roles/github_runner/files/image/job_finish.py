#!/usr/bin/python3 -I
"""Push what a Claude job left behind, for the workflow's step after Claude.

    claude-job-finish
    claude-job-finish go-on <number> <why> [--unrun]    claude-job-queue's, for a draft left with work

Whatever stopped Claude, a usage limit, the time limit or a crash, nothing
it did is lost: uncommitted work is committed, the branch pushed, and a
draft PR opened if there is none. It does nothing when Claude left
everything pushed, and never pushes the default branch: work left on it
moves to wip/<number>-interrupted-<run>. The draft closes the issue, or,
for an issue done in parts, says only that it is a part of it, which the
lead numbers: merging it must not close the issue. Once there is a PR, the
conversation is there, so its notes go on the PR, and on the issue only
when nothing was pushed and no PR exists.

Any related repository the job cloned beside the checkout gets the same, in
its own PR, which says what it is part of and closes nothing, since the
issue is in another repository. One that fails stops none of the others:
the script goes on, and exits 1 at the end.

A branch that moved on GitHub while the job worked, by another job or a
push, refuses the push, and nothing on GitHub's has what the job had. That
goes to <branch>-job-<run> instead, and the PR says so: nothing is lost,
and nothing is overwritten. A branch GitHub still has as this job last
pushed it is the job's own, and what Claude rewrote since, a rebase or a
fix folded into a commit, is pushed over it with a lease on that commit.
So is one GitHub still has as the job found it, which the oldest entry of
its remote-tracking ref's reflog says, when every commit it had then has
one of the same subject on HEAD: the job rewrote them, a rebase or a fold,
and dropped none. A `fixup!`, `squash!` or `amend!` commit is kept when its
target's subject is on HEAD, and a WIP commit an earlier job's end wrote
is kept by what the job went on to. Patches would be too strict, since a
rebase that resolves a conflict changes them. A branch another job pushed last is
the rule, not the exception, for a job asked to rebase.

A branch whose PR was merged or closed while the job went on, which the
job left at that PR's head, gets no push and no draft: there is nothing
new to hold, and the merged PR is the one its threads are tidied on. The
head is the PR's, not GitHub's branch, which a repository may delete on
the merge, and a push would bring it back. Work the job did
add after that goes to a draft as any other, which names the earlier PR.

A job cut off midway through a rebase leaves HEAD detached, on the
commits replayed so far. The branch is the one the rebase names, never
"HEAD", and since HEAD lacks the commits not yet replayed, GitHub's branch
is never pushed over then: the work goes to <branch>-job-<run>, and the PR
says the rebase is to finish. A HEAD detached otherwise is work on no
branch, and goes to wip/<number>-interrupted-<run> as on the default one.

A lead that stopped with work left writes Status: working in Progress, as
it does while a job goes on. If the job ends there, on its time or cut off,
the work goes on by itself: this comments `@<bot> continue` on the PR,
marked as the workflow's own, which the workflow takes from the App's bot
as from a person. A lead that ended well with work left goes on whenever it
stopped, since one stopped its first part 23 minutes early without asking
for the next, but not one that ended before half the job's time with no
commit of the job's on HEAD, nor one or work left uncommitted in a related
repository: it judged the next step too long for its time, and four jobs
of the same level in a row each did the same in under a minute, so the PR
names the levels that give more time, or, past the longest, how to split
the work. A failed one goes on after at least half the job's time, a part
cut off at its limit, and before that only when the job moved something, so
that a crash that does nothing does not go round again, while a Claude
killed 20 minutes into its work, which was once left to the owner, goes on:
something committed since the job started, this script's own commit of
what was left among it, or, against what the continue that started the job
recorded, a new head, a check turned green or Next rewritten. A job no
such continue started is compared with its own start: a PR it opened, a
check that finished green since, or a Next other than the one its event
carried. A cancelled one goes on when it was cut off at
its part's limit, which GitHub ends as cancelled, or when GitHub gave up on
the runner, which a wifi stall on the box does to every job at once and
GitHub says in the job's annotation, never when someone cancelled the
run. Either way only while the work moves: a
continue records the PR's head, its green checks and the text of
Progress's Next, in a mark the lead may not write, and a job moved nothing
when it left the head where it was, turned no check green and left Next as
it was. After IDLE_ROUNDS such jobs in a row the work is the owner's. Work
that moves goes on, ROUNDS jobs in all since someone on the allow-list
last commented on the PR, so one piece of work cannot keep the queue for
good; the last one's comment tells the lead to make ready what stands on
its own. Four in a row once handed over work that was nearly done. A job
that goes on says only
that: no note that it stopped, which the continue right after it would
make false.
A job whose Claude stopped at the usage limit, which WAITING says, is left
at working, with no note that it stopped: claude-job-retry says when it
starts again, once the limit resets.
Otherwise it says in Progress, asked, and on the PR, that the work waits
for someone, so no PR reads as being worked on when nothing is: a job
someone cancelled, a failure early on, a lead that ended early with
nothing committed, rounds it could not count, work that stopped moving,
and work that went on ROUNDS times and is still not done, where the note
says what the owner can do with it: another round, the rest in parts, or a
session of their own with the labels off. claude-job-queue continues a
stopped draft by itself, and never an asked one, so none of these is
stopped: that is the lead's word alone, for a job out of turns or
context. The draft it opens for work left without a PR says asked too.
A PR the lead marked ready is done: a Progress it left at working says
done, with no note, since nothing waits. A draft whose Progress says done,
from a lead that ran out of time before `gh pr ready`, is marked ready
through `claude-job-checks --ready`, the gate the lead's own passes: a
passing "Tried" at the head where the level needs one, and green checks.
What the gate refuses is mostly the lead's to fix, so Progress goes back
to working and the work goes on by the same rule as other work left, with
the gate's reason in the continue; where that rule gives up, Progress says
asked, with the reason, and one comment says so. When the gate refuses
because someone on the allow-list asked for more, Progress says working
and nothing is commented: that comment's job waits already, and a continue
would take its place in the concurrency group.

The action's own comment on the thread, "Claude Code is working…" with a
link to this run, is only updated when its step ends by itself, and the
later parts of a job do not touch it, so one that still says working is
replaced with how the job ended and the PR's Status. Another run's comment
is left.

`go-on <number> <why> [--unrun]` is the queue's, for a draft left with work that no
job is on: the same rule, so there is one of it. It comments the continue
and prints `continued`, or, for work that stopped moving or used its
rounds, says asked in Progress, by the same edit, with the same note, once,
since an asked draft is never the queue's again, and prints `asked`.
With `--unrun`, the queue's word that the run of the last continue never
had a runner, that continue counts towards ROUNDS but not as one that
moved nothing. A
draft with no work left prints `left`. It reads GITHUB_REPOSITORY,
GITHUB_WORKFLOW, CLAUDE_ALLOWED_IDS, CLAUDE_APP_BOT_ID, and RUN_URL or the
run's own URL from GITHUB_SERVER_URL and GITHUB_RUN_ID.

Then it hides as outdated the bot's comments that earlier jobs left on
the thread and the PR and that say nothing now: a stopped note, a marked
`@<bot>` that started a job, and the action's tracking comment where it
holds no more than its placeholder. What a lead wrote, the cost comment
and anything this job posted stay. Hidden, not deleted: the marks are what
the rounds are counted from, and the API still lists them.

The slot's stack, if its repository has one, is the executor's: it stays
up, for the user to try the change, until the slot's next up or until it
has been idle too long.

A PR marked ready goes back to a draft before anything is pushed to it, as
the lead's rules have the lead do: a repository may run its checks on a
ready PR's every push and skip a draft's, and work left over is no PR ready
for review. The lead marks it ready again when the work is done, which runs
the checks once.

Those commits skip the repository's hooks: nothing is lost means nothing,
not even to a commit message rule, and the lead folds them away when it
continues.

On a PR, claude-code-action replaces the repository's Claude settings with
the default branch's before Claude starts, since the PR's head is not
trusted, and leaves them changed in the checkout. Those are not work: saved,
they would undo the PR's own changes to them. So a job on a PR leaves them
out of what it commits, as the action does, and an uncommitted change to one
of them is not saved.

It reads from the environment: OUTCOME (the Claude step's), RUNNER_TEMP
(for claude-job-part's record of when the last part's limit fell), NUMBER (the
issue's or PR's), DEFAULT_BRANCH, LEVEL (the labels' level, for the PR it
opens), RUN_URL, BOT_NAME, BOT_EMAIL and GITHUB_RUN_ID, and for the related
repositories CLAUDE_RELATED_REPOS, GITHUB_REPOSITORY and GITHUB_WORKSPACE,
and GITHUB_EVENT_PATH for whether the job is on a PR, what its Progress
said then and which continue started it. Going on by itself
takes STARTED and MINUTES (claude-job-level's), CLAUDE_ALLOWED_IDS and
CLAUDE_APP_BOT_ID, and GITHUB_WORKFLOW, whose own checks do not count;
without the first four the work waits. gh finds its token in GH_TOKEN.

Standard library only, on the image's python3.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

# The bot's name, the consumer's: what a comment mentions to start a job,
# and what the labels and the workflow's own marks begin with. The runner's
# unit sets it. Letters, digits and dashes only, since it goes into patterns.
BOT = os.environ.get("CLAUDE_BOT") or "claude"
if not re.fullmatch(r"[A-Za-z0-9-]+", BOT):
    raise SystemExit(f"CLAUDE_BOT is not a name: {BOT!r}")

NAME = re.compile(r"[A-Za-z0-9._-]+")
# claude-job-part's record of a later part's limit, its first part's
# length, and how near the limit a part ends to have been cut off by it.
ENDS = "claude-part-ends"
PART_MINUTES = 52
CUT_OFF_SLACK = 60
TRACKING = re.compile(r"^(\*\*Claude (finished|encountered)|Claude Code is working)")
PLACEHOLDER = "I'll analyze this and get back to you."
COMMENTS = """
query($owner: String!, $name: String!, $number: Int!, $endCursor: String) {
  repository(owner: $owner, name: $name) {
    issueOrPullRequest(number: $number) {
      ... on Issue { comments(first: 100, after: $endCursor) { ...page } }
      ... on PullRequest { comments(first: 100, after: $endCursor) { ...page } }
    }
  }
}
fragment page on IssueCommentConnection {
  pageInfo { hasNextPage endCursor }
  nodes { id createdAt isMinimized body author { __typename login } }
}
"""
HIDE = "mutation($id: ID!) { minimizeComment(input: {subjectId: $id, classifier: OUTDATED}) { clientMutationId } }"
# GitHub's annotation on a job whose runner it stopped hearing from.
LOST = "lost communication with the server"
# What claude-code-action puts back from the default branch on a PR.
RESTORED = (
    ".claude", ".mcp.json", ".claude.json", ".gitmodules", ".ripgreprc", "CLAUDE.md", "CLAUDE.local.md", ".husky",
)

# What runs a command and gives its output, sh or a test's stand-in, and
# the environment the steps hand over.
Run = Callable[..., str]
Env = Mapping[str, str]


def sh(*argv: str) -> str:
    """Run a command and give what it printed; a failure raises."""
    return subprocess.run(argv, check=True, capture_output=True, text=True).stdout.strip()


def on_a_pr(env: Env) -> bool:
    """Whether the event that started the job is on a PR."""
    path = env.get("GITHUB_EVENT_PATH", "")
    if not path:
        return False
    with open(path) as file:
        event = json.load(file)
    return bool(event.get("pull_request") or (event.get("issue") or {}).get("pull_request"))


def parted(run: Run, number: str) -> bool:
    """Whether the issue is done in parts: a PR says on its first line that
    it is one of them; a stranger's saying so only keeps a draft from
    closing the issue.
    Best effort: what cannot be read is no.
    """
    part = re.compile(rf"^Part \d+/\d+ of #{number}\s*$")
    try:
        lines = run(
            "gh", "pr", "list", "--state", "all", "--search", f"#{number} in:body", "--json", "body",
            "--jq", '.[] | .body | split("\\n")[0]',
        )
    except subprocess.CalledProcessError as error:
        print(f"::warning::Could not tell whether #{number} is done in parts: {getattr(error, 'stderr', '') or error}")
        return False
    return any(part.match(line.strip()) for line in lines.splitlines())


def body(number: str, outcome: str, level: str, part: bool = False, earlier: str = "") -> str:  # noqa: FBT001, FBT002 (the callers pass it by position)
    """The draft's body for work Claude left without a PR, which closes the
    issue or is only a part of it, and names the branch's earlier PR, merged
    or closed, when it has one.
    """
    first = f"Part of #{number}" if part else f"Closes #{number}"
    after = f" The branch's earlier PR, {earlier}, is merged or closed: this holds what came after it." if earlier else ""
    return f"""{first}

Opened by the workflow: Claude stopped ({outcome}) before it opened a PR.{after}
Comment `@{BOT} continue` here to pick the work up.

<details><summary>Progress</summary>

Level: {level} · Status: asked: {outcome}
Next: read the commits on this branch and the issue, and carry on.
</details>
"""


def sibling_body(primary: str, number: str, outcome: str, level: str) -> str:
    """The draft's body in a related repository, which points at the issue in the job's own."""
    return f"""Part of {primary}#{number}.

Opened by the workflow: Claude stopped ({outcome}) before it opened a PR here.
Comment `@{BOT} continue` on {primary}#{number} or its PR to pick the work up.

<details><summary>Progress</summary>

Level: {level} · Status: asked: {outcome}
Next: read the commits on this branch and {primary}#{number}, and carry on.
</details>
"""


WORKING = re.compile(r"(Status: )working\b[^\n<]*")
# A Progress the lead set to done, on a draft it may not have marked ready.
DONE = re.compile(r"(Status: )done\b[^\n<]*")
# How much of the ready gate's reason the status line carries.
REASON_CHARS = 200
# What the action's tracking comment says until its step ends by itself.
STILL_WORKING = re.compile(r"Claude Code is working[…\.]{1,3}")
STATUS_LINE = re.compile(r"Status: ([^\n<]*)")
# claude-job-checks --ready's exit when someone has asked for more.
ASKED_MORE = 3
# A Progress that says work is left, which an end of the workflow's rewrites.
LEFT = re.compile(r"(Status: )(?:working|stopped)\b[^\n<]*")
# What marks the workflow's own "@<bot> continue", which the workflow
# takes from the App's bot. The lead's commands may not carry it: see
# claude-job-vouch --hook.
AUTO = f"<!-- {BOT}:auto-continue -->"
# How many jobs go on by themselves, in all, before the work waits for
# someone on the allow-list, and how many in a row may move nothing.
# claude-job-queue counts the same ROUNDS, and claude-job-vouch's cap on
# the bot's comments is above it. SPENT and STUCK are go_on's words for a
# work that used up the one or the other.
ROUNDS = 12
IDLE_ROUNDS = 2
SPENT = -1
STUCK = -3
# What a continue records of the PR, to tell the next time whether the job
# after it moved anything. An `auto-` mark, so the lead may not write it.
STATE = re.compile(rf"<!-- {re.escape(BOT)}:auto-state head=(\w*) next=(\w*) green=([\w,]*) idle=(\d+) -->")
# Progress's Next, to the end of its section.
NEXT = re.compile(r"^Next:(.*?)(?=</details>|\Z)", re.MULTILINE | re.DOTALL)
# What the last continue tells the lead.
LAST = (
    " This is the last one: make ready what stands on its own and propose issues for the rest, as your rules say."
)
# go_on's word for a lead that ended well, early, with nothing committed:
# the next job would get the same time and stop the same way.
IDLE = -2
# The levels a comment can ask for that give more time, with their minutes,
# as claude-job-level has them.
LONGER = (("review", 60), ("full", 100))


@dataclass(frozen=True)
class State:
    """What a continue records of a PR: its head, the checks green at it,
    Progress's Next, and how many jobs in a row had moved none of them.
    """

    head: str
    step: str
    green: frozenset[str]
    idle: int = 0

    def mark(self) -> str:
        """The hidden mark that carries it in the continue's comment."""
        green = ",".join(sorted(self.green))
        return f"<!-- {BOT}:auto-state head={self.head} next={self.step} green={green} idle={self.idle} -->"


def continues(run: Run, number: str, env: Env) -> list[str]:
    """The bot's marked continues on the PR since someone on the allow-list
    last commented on it, oldest first.
    """
    allowed = {str(each) for each in json.loads(env["CLAUDE_ALLOWED_IDS"])}
    lines = run(
        "gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/issues/{number}/comments", "--paginate",
        "--jq", ".[] | [(.user.id | tostring), .body] | tojson",
    )
    found: list[str] = []
    for line in lines.splitlines():
        if not line:
            continue
        user, text = json.loads(line)
        if str(user) in allowed:
            found = []
        elif str(user) == env["CLAUDE_APP_BOT_ID"] and AUTO in (text or ""):
            found.append(text)
    return found


def digest(text: str) -> str:
    """A short name for a text, safe inside a mark."""
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:12]


def view(run: Run, number: str, env: Env) -> dict[str, Any]:
    """What GitHub says of the PR that movement is read from."""
    return json.loads(run(
        "gh", "pr", "view", number, "-R", env["GITHUB_REPOSITORY"],
        "--json", "headRefOid,body,statusCheckRollup,createdAt",
    ))


def step_of(text: str) -> str:
    """The name of Progress's Next in a PR's body, or '' when it has none."""
    steps = NEXT.findall(text)
    return digest(steps[-1]) if steps else ""


def green_checks(found: Mapping[str, Any], env: Env) -> list[dict[str, Any]]:
    """The PR's green checks, its own workflow's left out."""
    return [
        check for check in found.get("statusCheckRollup") or []
        if "SUCCESS" in (check.get("conclusion"), check.get("state"))
        and check.get("workflowName") != env.get("GITHUB_WORKFLOW")
    ]


def state_from(found: Mapping[str, Any], env: Env) -> State:
    """The state of the PR GitHub described."""
    green = {
        digest(f"{check.get('workflowName', '')}/{check.get('name') or check.get('context', '')}")
        for check in green_checks(found, env)
    }
    return State(head=found["headRefOid"], step=step_of(found.get("body") or ""), green=frozenset(green))


def state_of(run: Run, number: str, env: Env) -> State:
    """The PR as it is now."""
    return state_from(view(run, number, env), env)


def recorded(text: str) -> State | None:
    """The state a continue's comment carries, or None."""
    found = STATE.search(text)
    if not found:
        return None
    head, step, green, idle_jobs = found.groups()
    return State(head=head, step=step, green=frozenset(filter(None, green.split(","))), idle=int(idle_jobs))


def moved_on(last: State | None, now: State) -> State:
    """now, with the jobs in a row that moved nothing counted since last. A
    check seen green at this head stays seen, so one rerun is no movement.
    """
    if last is None:
        return now
    same_head = now.head == last.head
    moved = not same_head or now.step != last.step or bool(now.green - last.green)
    green = now.green | last.green if same_head else now.green
    return State(head=now.head, step=now.step, green=green, idle=0 if moved else last.idle + 1)


def event_of(env: Env) -> dict[str, Any]:
    """The event that started the job, or {} when there is none to read."""
    path = env.get("GITHUB_EVENT_PATH", "")
    if not path:
        return {}
    with open(path) as event_file:
        return json.load(event_file)


def started_by(event: Mapping[str, Any], env: Env) -> State | None:
    """What the continue that started the job recorded, when one of the
    bot's did.
    """
    comment = event.get("comment") or {}
    if str((comment.get("user") or {}).get("id")) != env.get("CLAUDE_APP_BOT_ID"):
        return None
    return recorded(comment.get("body") or "")


def since(stamp: str | None, started: int) -> bool:
    """Whether a GitHub time is at or after the job's start."""
    return bool(stamp) and datetime.fromisoformat(str(stamp)).timestamp() >= started


def moved_early(run: Run, number: str, env: Env, now: float) -> bool:
    """Whether a job that failed early moved something: a commit of its own,
    or, on its PR, what the continue that started it did not have, or, for a
    job none started, what was not there when it began. Best effort: what
    cannot be read moved nothing, and the work waits.
    """
    if not idle(run, env, now):
        return True
    try:
        event = event_of(env)
        found = view(run, number, env)
        before = started_by(event, env)
        if before is not None:
            return moved_on(before, state_from(found, env)).idle == 0
        started = int(env["STARTED"])
        if since(found.get("createdAt"), started):
            return True
        if any(since(check.get("completedAt"), started) for check in green_checks(found, env)):
            return True
        # A comment on a PR carries its description as it was then.
        issue = event.get("issue") or {}
        then = event.get("pull_request") or (issue if issue.get("pull_request") else None)
        return then is not None and step_of(then.get("body") or "") != step_of(found.get("body") or "")
    except (KeyError, TypeError, ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"::warning::Could not tell whether #{number}'s job moved: {getattr(error, 'stderr', '') or error}")
        return False


def next_round(run: Run, number: str, env: Env, unrun: bool = False) -> tuple[int, str]:  # noqa: FBT001, FBT002 (the callers pass it by position)
    """The round the work would go on in and the mark its continue carries,
    or SPENT or STUCK with no mark. A PR that cannot be read counts as one
    nothing moved on, so it neither goes on for ever nor waits at once. An
    unrun last continue had no job to move anything.
    """
    earlier = continues(run, number, env)
    if len(earlier) >= ROUNDS:
        return SPENT, ""
    last = recorded(earlier[-1]) if earlier else None
    try:
        state = moved_on(last, state_of(run, number, env))
    except (KeyError, TypeError, ValueError, subprocess.CalledProcessError) as error:
        print(f"::warning::Could not tell what #{number}'s last job moved: {getattr(error, 'stderr', '') or error}")
        state = State(last.head, last.step, last.green, last.idle + 1) if last else None
    if unrun and last and state:
        state = replace(state, idle=min(state.idle, last.idle))
    if state is not None and state.idle >= IDLE_ROUNDS:
        return STUCK, ""
    return len(earlier) + 1, state.mark() if state else ""


def lost(run: Run, env: Env) -> bool:
    """Whether GitHub ended this job for losing its runner, as its
    annotation says. Best effort: what it cannot read is no.
    """
    repo = env.get("GITHUB_REPOSITORY", "")
    attempt = env.get("GITHUB_RUN_ATTEMPT") or "1"
    try:
        jobs = json.loads(run("gh", "api", f"repos/{repo}/actions/runs/{env['GITHUB_RUN_ID']}/attempts/{attempt}/jobs"))
        ids = [job["id"] for job in jobs["jobs"] if job.get("runner_name") == env.get("RUNNER_NAME")]
        if len(ids) != 1:
            return False
        notes = json.loads(run("gh", "api", f"repos/{repo}/check-runs/{ids[0]}/annotations"))
        return any(LOST in (note.get("message") or "") for note in notes)
    except (KeyError, TypeError, ValueError, subprocess.CalledProcessError) as error:
        print(f"::warning::Could not read why the job was cancelled: {getattr(error, 'stderr', '') or error}")
        return False


def part_ends(env: Env) -> float:
    """When the last part had its limit, as claude-job-part records it."""
    try:
        with open(os.path.join(env["RUNNER_TEMP"], ENDS)) as ends_file:
            return float(ends_file.read())
    except (KeyError, OSError, ValueError):
        return int(env["STARTED"]) + min(int(env["MINUTES"]), PART_MINUTES) * 60


def early(env: Env, now: float) -> bool:
    """Whether the job has had less than half its time."""
    return now - int(env["STARTED"]) < int(env["MINUTES"]) * 60 / 2


def idle(run: Run, env: Env, now: float) -> bool:
    """Whether the lead ended before half the job's time with nothing of
    this job's committed on HEAD, a rebase's included, in the checkout or
    a related repository, nor left uncommitted in one: one that judged the
    next step too long for its time, which a new job of the same level
    would judge the same. The checkout's own uncommitted work is committed
    before this is asked; a related repository's only after.
    """
    started = int(env["STARTED"])
    if not early(env, now):
        return False
    try:
        related = [("git", "-C", path) for _, path in siblings(env)]
        for git in [("git",), *related]:
            if int(run(*git, "log", "-1", "--format=%ct", "HEAD") or "0") >= started:
                return False
        return not any(run(*git, "status", "--porcelain") for git in related)
    except (KeyError, ValueError, subprocess.CalledProcessError):
        return False


def go_on(run: Run, pr: str, outcome: str, env: Env, now: float) -> tuple[int, str]:
    """The round the work goes on in by itself and its continue's mark, or
    with no mark: 0 when it waits, SPENT when it would go on but has gone
    on ROUNDS times already, STUCK when it has stopped moving, or IDLE when
    the lead ended early having done nothing.
    """
    if outcome not in ("success", "failure", "cancelled") or not env.get("STARTED", "") or not env.get("MINUTES", ""):
        return 0, ""
    number = pr.rstrip("/").rsplit("/", 1)[-1]
    if outcome == "failure" and early(env, now) and not moved_early(run, number, env, now):
        return 0, ""
    if outcome == "success" and idle(run, env, now):
        return IDLE, ""
    if outcome == "cancelled" and abs(now - part_ends(env)) > CUT_OFF_SLACK and not lost(run, env):
        return 0, ""
    try:
        return next_round(run, number, env)
    except (KeyError, ValueError, subprocess.CalledProcessError) as error:
        print(f"::warning::Could not count the rounds, so the work waits: {error}")
        return 0, ""


def own_push(git: Run, branch: str) -> str:
    """What this checkout last pushed to branch, when nothing has updated
    its remote-tracking ref since; '' otherwise. Read before any fetch,
    which would update it.
    """
    tracking = f"refs/remotes/origin/{branch}"
    try:
        if git("reflog", "show", "-n", "1", "--format=%gs", tracking).startswith("update by push"):
            return git("rev-parse", tracking)
    except subprocess.CalledProcessError:
        pass
    return ""


def start_of(git: Run, branch: str) -> str:
    """What GitHub's branch was when the job first fetched it: the oldest
    entry of its remote-tracking ref's reflog, or '' when there is none.
    """
    try:
        entries = git("reflog", "show", "--format=%H", f"refs/remotes/origin/{branch}").split()
    except subprocess.CalledProcessError:
        return ""
    return entries[-1] if entries else ""


FOLDED = re.compile(r"^(?:(?:fixup|squash|amend)! )+")
# The subject of the commit this script makes of work left uncommitted.
INTERRUPTED = "WIP: interrupted ("


def rewrote(git: Run, start: str) -> bool:
    """Whether each commit start had that HEAD lacks has one of the same
    subject on HEAD since start: rewritten, by a rebase or a fold, not
    dropped. A fold's commit counts by its target's subject, and the WIP
    commit of an earlier job's end as kept, since its work is what the
    job went on from.
    """
    gone = git("log", "--format=%s", f"HEAD..{start}").splitlines()
    kept = set(git("log", "--format=%s", f"{start}..HEAD").splitlines())
    return all(
        subject.startswith(INTERRUPTED) or FOLDED.sub("", subject) in kept for subject in gone
    )


def lease(git: Run, branch: str, on: str) -> bool:
    """Push HEAD over GitHub's branch while it is still at on; whether it went."""
    try:
        git("push", "--no-verify", f"--force-with-lease=refs/heads/{branch}:{on}", "origin", f"HEAD:refs/heads/{branch}")
    except subprocess.CalledProcessError:
        return False
    return True


def push(git: Run, branch: str, run_id: str, midway: bool = False) -> str:  # noqa: FBT001, FBT002 (the callers pass it by position)
    """Push HEAD to branch, or when GitHub's has moved on to what HEAD
    lacks, to a branch of its own. The branch pushed to; '' when GitHub's
    branch already has everything. GitHub's still at what this job pushed
    itself, which Claude has rewritten since, is pushed over, and so is
    GitHub's still at what the job started from, when HEAD rewrote its
    commits rather than dropping any. Midway through a rebase, HEAD lacks
    the commits not yet replayed, so GitHub's branch, when there is one,
    is never pushed over.
    """
    mine = start = ""
    if midway and git("ls-remote", "origin", f"refs/heads/{branch}"):
        git("fetch", "-q", "origin", f"refs/heads/{branch}")
    else:
        try:
            git("push", "--no-verify", "origin", f"HEAD:refs/heads/{branch}")
        except subprocess.CalledProcessError:
            mine, start = own_push(git, branch), start_of(git, branch)
            git("fetch", "-q", "origin", f"refs/heads/{branch}")
        else:
            return branch
    try:
        git("merge-base", "--is-ancestor", "HEAD", "FETCH_HEAD")
    except subprocess.CalledProcessError:
        pass
    else:
        return ""
    theirs = git("rev-parse", "FETCH_HEAD")
    if mine and mine == theirs and lease(git, branch, mine):
        return branch
    if start and start != mine and start == theirs and rewrote(git, start) and lease(git, branch, start):
        return branch
    rescue = f"{branch}-job-{run_id}"
    git("push", "--no-verify", "origin", f"HEAD:refs/heads/{rescue}")
    return rescue


def rebasing(git: Run) -> str:
    """The branch a rebase stopped midway is rebasing, or ''. HEAD is
    detached then, and `rev-parse --abbrev-ref HEAD` says only "HEAD":
    a job cut off in a rebase once pushed its work to a branch of that
    name, and opened a second PR for its own.
    """
    for state in ("rebase-merge", "rebase-apply"):
        path = git("rev-parse", "--path-format=absolute", "--git-path", f"{state}/head-name")
        try:
            with open(path) as head_file:
                name = head_file.read().strip()
        except OSError:
            continue
        return name.removeprefix("refs/heads/") if name.startswith("refs/heads/") else ""
    return ""


def checked_out(git: Run) -> tuple[str, bool]:
    """The branch the work is on, '' for none, and whether a rebase of it
    stopped midway.
    """
    if midway := rebasing(git):
        return midway, True
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    return ("" if branch == "HEAD" else branch), False


def unpushed(git: Run, branch: str) -> bool:
    """Whether HEAD is not what GitHub's branch already is. A branch the
    lead pushed and marked ready is ahead of the default branch too, and
    pushing it again changes nothing, so its PR stays ready.
    """
    remote = git("ls-remote", "origin", f"refs/heads/{branch}").split()
    return not remote or remote[0] != git("rev-parse", "HEAD")


def earlier_pr(run: Run, branch: str) -> tuple[str, str]:
    """The branch's newest PR that is no longer open, merged or closed, and
    its head commit; ('', '') when there is none.
    """
    found = run(
        "gh", "pr", "list", "--head", branch, "--state", "all", "--json", "url,state,headRefOid",
        "--jq", '[.[] | select(.state != "OPEN")][0] // empty | "\\(.url) \\(.headRefOid)"',
    ).split()
    return (found[0], found[1]) if len(found) == 2 else ("", "")  # noqa: PLR2004  (the URL and the commit)


def to_draft(run: Run, pr: str) -> None:
    """A ready PR back to a draft, before a push to it that changes its
    branch. Best effort: a PR left ready costs a check run, never the work.
    """
    try:
        if not json.loads(run("gh", "pr", "view", pr, "--json", "isDraft") or "{}").get("isDraft", True):
            run("gh", "pr", "ready", pr, "--undo")
    except (ValueError, subprocess.CalledProcessError) as error:
        print(f"::warning::Could not make {pr} a draft again: {getattr(error, 'stderr', '') or error}")


def rescued_note(branch: str, rescue: str, url: str, midway: bool = False) -> str:  # noqa: FBT001, FBT002 (the callers pass it by position)
    """What the thread is told when the work went to a branch of its own, and what to do with it."""
    if midway:
        return (
            f"This job stopped midway through a rebase of `{branch}`, so what it had then is on `{rescue}`, and "
            f"`{branch}` is as it was, with the commits the rebase had not reached yet. Finish the rebase from "
            f"`{branch}` again, taking what `{rescue}` resolved. [Job run]({url})"
        )
    return (
        f"`{branch}` moved on GitHub while this job worked, by another job or a push, so what this job had at its "
        f"end is on `{rescue}` instead of lost. Compare the two and take what is missing. [Job run]({url})"
    )


def with_status(text: str, status: str) -> str:
    """The PR's body with its Progress at status, where it said work is left."""
    return LEFT.sub(lambda found: found[1] + status, text, count=1)


def mark_ready(run: Run, pr: str, text: str, env: Env, now: float) -> bool:
    """A draft whose lead wrote done and ran out of time before `gh pr
    ready`: marked ready through the lead's own gate, or, refused, put back
    to work with the gate's reason. True: either way nothing more is said.
    """
    try:
        run("claude-job-checks", "--ready", pr)
    except subprocess.CalledProcessError as error:
        reason = (error.stdout or error.stderr or "").strip() or f"the gate exited {error.returncode}"
        if error.returncode == ASKED_MORE:
            run("gh", "pr", "edit", pr, "--body", DONE.sub(lambda found: found[1] + "working", text, count=1))
            print(f"{pr}: someone asked for more, so their job goes on with it.")
            return True
    else:
        print(f"{pr}: Progress said done, so it is marked ready.")
        return True
    refused(run, pr, text, reason.replace("<!--", ""), env, now)
    return True


def refused(run: Run, pr: str, text: str, reason: str, env: Env, now: float) -> None:  # noqa: PLR0913, PLR0917 (what mark_ready hands on)
    """Go on with a done draft the gate refuses, by the rule other work left
    goes on by, or ask the owner where that gives up.
    """
    url = env["RUN_URL"]
    again, mark = go_on(run, pr, env["OUTCOME"], env, now)
    if again > 0:
        run("gh", "pr", "edit", pr, "--body", DONE.sub(lambda found: found[1] + "working", text, count=1))
        why = "Progress said done, but the ready gate refuses it, so the work goes on in a new job by itself"
        note = continue_note(again, mark, why)
        run("gh", "pr", "comment", pr, "--body", f"{note} [Job run]({url})\n\nThe gate: {reason}")
        return
    line = " ".join(reason.replace("<", "").replace(">", "").split())
    if len(line) > REASON_CHARS:
        line = line[: REASON_CHARS - 1] + "…"
    run("gh", "pr", "edit", pr, "--body", DONE.sub(lambda found: found[1] + "asked: " + line, text, count=1))
    if again in (IDLE, SPENT, STUCK):
        usual = idle_note(env, url) if again == IDLE else spent_note(url, again)
        run("gh", "pr", "comment", pr, "--body", f"{usual}\n\nThe ready gate refuses it: {reason}")
        return
    note = (
        f"Progress said done, but the job ended before marking this PR ready, and the ready gate refuses it: "
        f"{reason}\n\nIt stays a draft. [Job run]({url})"
    )
    run("gh", "pr", "comment", pr, "--body", note)


# Each return is one way a job ends, and they read best in a row.
def settle(run: Run, pr: str, outcome: str, env: Env, now: float | None = None) -> bool:  # noqa: PLR0911
    """A Progress left at working, now that this job is done with it: the
    next job goes on, or it says the work waits. Whether it went on. A PR
    the lead marked ready is done, whatever its Progress still says: only
    the lead forgot to update it, so it says done, with no note, since a
    note that it stopped would be false. A draft the lead left at done is
    marked ready, through the gate the lead's own `gh pr ready` passes, or
    goes on with its reason. Whether it said on the PR what comes next: that
    the work goes on, or, when it stopped moving or used its rounds, what
    the user can do with it.
    """
    if env.get("WAITING", ""):
        # Stopped at the usage limit: claude-job-retry starts it again once
        # the limit resets, and says so, so Progress stays at working.
        return False
    url = env["RUN_URL"]
    found = json.loads(run("gh", "pr", "view", pr, "--json", "body,isDraft") or "{}")
    text = found.get("body") or ""
    if found.get("isDraft") and DONE.search(text):
        return mark_ready(run, pr, text, env, time.time() if now is None else now)
    if not WORKING.search(text):
        return False
    if not found.get("isDraft", True):
        run("gh", "pr", "edit", pr, "--body", with_status(text, "done"))
        return False
    now = time.time() if now is None else now
    again, mark = go_on(run, pr, outcome, env, now)
    if again > 0:
        ended = "ended early" if outcome == "failure" and early(env, now) else "ran out of time"
        note = continue_note(
            again, mark, f"The job {ended} with work left, so the work goes on in a new job by itself",
        ) + f" [Job run]({url})"
        run("gh", "pr", "comment", pr, "--body", note)
        return True
    # Work that does not go on by itself waits for the owner, so asked, which
    # claude-job-queue leaves alone: stopped is the lead's word alone.
    status = "asked: " + ("the job's time ran out" if outcome == "success" else outcome)
    if again in (SPENT, STUCK):
        status = "asked: " + gave_up(again)
    if again == IDLE:
        status = "asked: ended early with nothing committed"
    run("gh", "pr", "edit", pr, "--body", with_status(text, status))
    if again in (IDLE, SPENT, STUCK):
        run("gh", "pr", "comment", pr, "--body", idle_note(env, url) if again == IDLE else spent_note(url, again))
        return True
    if outcome == "success":
        note = f"Stopped with work left: the job's time ran out. Comment `@{BOT} continue` to go on. [Job run]({url})"
        run("gh", "pr", "comment", pr, "--body", note)
    return False


def continue_note(again: int, mark: str, why: str) -> str:
    """The comment that continues a PR, in its round again of ROUNDS."""
    last = LAST if again == ROUNDS else ""
    marks = f"{AUTO}\n{mark}" if mark else AUTO
    return f"@{BOT} continue\n\n{marks}\n{why}, {again} of {ROUNDS} in all.{last}"


def gave_up(again: int) -> str:
    """Why work that went on by itself waits now, SPENT or STUCK."""
    if again == STUCK:
        return f"nothing moved in the last {IDLE_ROUNDS} jobs"
    return f"not done after {ROUNDS} jobs"


def idle_note(env: Env, url: str) -> str:
    """What the PR is told when the lead ended early with nothing committed:
    the levels that give more time, or, at the longest, how to split the work.
    """
    minutes = int(env["MINUTES"])
    asks = [f"`@{BOT} {name}: continue`" for name, level_minutes in LONGER if level_minutes > minutes]
    said = (
        f"Stopped with work left: this job ended early and committed nothing, so it does not go on by itself, "
        f"since a new job at the same level would get the same {minutes} minutes."
    )
    if asks:
        return (
            f"{said} Comment {' or '.join(asks)} for more time, or add that level's label to the PR, "
            f"or `@{BOT} continue` as it is. [Job run]({url})"
        )
    return (
        f"{said} No level gives more: comment `@{BOT}` asking to split what is left into parts, each a PR of "
        f"its own, or `@{BOT} continue` as it is. [Job run]({url})"
    )


def spent_note(url: str, again: int) -> str:
    """What the PR is told when the work stopped moving, or went on ROUNDS
    times and is still not done.
    """
    said = (
        f"the last {IDLE_ROUNDS} jobs it went on in by itself moved nothing: no commit, no check turned green and "
        "no step of Next done"
        if again == STUCK else f"the work went on by itself {ROUNDS} times and is still not done"
    )
    return (
        f"Stopped with work left: {said}, so it waits for you. Comment "
        f"`@{BOT} continue` to give it another round; or `@{BOT}` asking to split what is left into "
        "parts, each a PR of its own; or take it to a session on your own machine, after removing the working "
        f"labels from this PR and its issue. [Job run]({url})"
    )


def resume(number: str, why: str, env: Env, run: Run = sh, unrun: bool = False) -> int:  # noqa: FBT001, FBT002 (the callers pass it by position)
    """claude-job-queue's: continue a draft left with work, or ask the owner
    when it stopped moving or used its rounds. Prints which, `continued`,
    `asked` or `left`, last.
    """
    repo = env["GITHUB_REPOSITORY"]
    found = json.loads(run("gh", "pr", "view", number, "-R", repo, "--json", "body") or "{}")
    text = found.get("body") or ""
    if not LEFT.search(text):
        print("left")
        return 0
    again, mark = next_round(run, number, env, unrun)
    if again > 0:
        note = continue_note(again, mark, f"{why}, and a runner is free, so the work goes on by itself")
        run("gh", "api", f"repos/{repo}/issues/{number}/comments", "-f", f"body={note}")
        print("continued")
        return 0
    url = env.get("RUN_URL") or f"{env['GITHUB_SERVER_URL']}/{repo}/actions/runs/{env['GITHUB_RUN_ID']}"
    run("gh", "pr", "edit", number, "-R", repo, "--body", with_status(text, "asked: " + gave_up(again)))
    run("gh", "pr", "comment", number, "-R", repo, "--body", spent_note(url, again))
    print("asked")
    return 0


def siblings(env: Env) -> list[tuple[str, str]]:
    """The related repositories the job cloned, as (name, path)."""
    names = [name.strip() for name in env.get("CLAUDE_RELATED_REPOS", "").split(",")]
    names = [name for name in names if NAME.fullmatch(name) and name.strip(".")]
    if not names:
        return []
    base = os.path.dirname(env["GITHUB_WORKSPACE"].rstrip("/"))
    paths = [(name, os.path.join(base, name)) for name in names]
    return [(name, path) for name, path in paths if os.path.isdir(os.path.join(path, ".git"))]


def create_pr(run: Run, create: list[str], title: str) -> str:
    """Open the PR as a draft, or marked WIP in its title where a draft is refused; its URL."""
    try:
        return run(*create, "--draft", "--title", title)
    except subprocess.CalledProcessError:
        # In case GitHub refuses a draft for this repository.
        return run(*create, "--title", f"[WIP] {title}")


def finish_sibling(name: str, path: str, env: Env, run: Run) -> str:
    """Push what the job left in a related repository; its PR's URL, if any."""
    outcome, number = env["OUTCOME"], env["NUMBER"]
    primary = env["GITHUB_REPOSITORY"]
    repo = f"{primary.split('/')[0]}/{name}"

    def git(*argv: str) -> str:
        return run("git", "-C", path, *argv)

    default = git("rev-parse", "--abbrev-ref", "origin/HEAD").removeprefix("origin/")
    branch, midway = checked_out(git)
    dirty = git("status", "--porcelain")

    if not branch or (branch == default and (dirty or git("log", "--oneline", f"origin/{default}..HEAD"))):
        branch = f"wip/{primary.split('/')[1]}-{number}-interrupted-{env['GITHUB_RUN_ID']}"
    if dirty:
        git("add", "-A")
        git("commit", "--no-verify", "-m", f"WIP: interrupted ({outcome}), work in progress on {primary}#{number}")
    if not git("log", "--oneline", f"origin/{default}..HEAD"):
        return ""

    pr = run("gh", "pr", "list", "-R", repo, "--head", branch, "--state", "open", "--json", "url", "--jq", ".[0].url // empty")
    if pr and unpushed(git, branch):
        to_draft(run, pr)
    pushed = push(git, branch, env["GITHUB_RUN_ID"], midway)
    if pushed != branch and pushed:
        run("gh", "pr" if pr else "issue", "comment", pr or number, *([] if pr else ["-R", primary]),
            "--body", rescued_note(branch, pushed, env["RUN_URL"], midway))
        return pr
    if pr or not pushed:
        return pr
    text = sibling_body(primary, number, outcome, env["LEVEL"])
    create = ["gh", "pr", "create", "-R", repo, "--head", branch, "--base", default, "--label", env["LEVEL"], "--body", text]
    return create_pr(run, create, f"WIP: {primary}#{number}, interrupted")


def outdated(body: str) -> bool:
    """Whether a comment of the bot's says nothing once a later job ran."""
    if body.startswith(("Stopped (", "Stopped with work left")) or f"<!-- {BOT}:auto-" in body:
        return True
    if body.startswith("Claude Code is working"):
        return True
    if TRACKING.match(body):
        said = body.split("---", 1)[1] if "---" in body else ""
        return said.strip() in ("", PLACEHOLDER)
    return False


def tidy(run: Run, env: Env, number: str) -> int:
    """Hide the bot's outdated comments from before this job on a thread;
    how many. Best effort: a comment left showing costs nothing.
    """
    if not env.get("STARTED", ""):
        return 0
    owner, name = env["GITHUB_REPOSITORY"].split("/")
    bot = env["BOT_NAME"].removesuffix("[bot]")
    hidden = 0
    try:
        lines = run(
            "gh", "api", "graphql", "--paginate", "-F", f"owner={owner}", "-F", f"name={name}",
            "-F", f"number={number}", "-f", f"query={COMMENTS}",
            "--jq", ".data.repository.issueOrPullRequest.comments.nodes[] | @json",
        )
        for line in lines.splitlines():
            comment = json.loads(line)
            author = comment.get("author") or {}
            if comment["isMinimized"] or author.get("__typename") != "Bot" or author.get("login") != bot:
                continue
            created = datetime.fromisoformat(comment["createdAt"]).timestamp()
            if created < int(env["STARTED"]) and outdated(comment["body"]):
                run("gh", "api", "graphql", "-f", f"query={HIDE}", "-f", f"id={comment['id']}")
                hidden += 1
    except (KeyError, ValueError, subprocess.CalledProcessError) as error:
        print(f"::warning::Could not hide the outdated comments on #{number}: {getattr(error, 'stderr', '') or error}")
    return hidden


def how_ended(run: Run, env: Env, pr: str) -> str:
    """What replaces a tracking comment: the PR's Status, when there is a PR
    to read it from, and the run's link.
    """
    status = ""
    if pr:
        found = STATUS_LINE.search(json.loads(run("gh", "pr", "view", pr, "--json", "body") or "{}").get("body") or "")
        status = found[1].strip().replace("<!--", "") if found else ""
    said = f"The PR's status: {status}" if status else f"The job's outcome: {env['OUTCOME']}"
    return f"**The job ended.** {said}\n\n[View job run]({env['RUN_URL']})"


def stale_tracking(run: Run, env: Env, kind: str, number: str) -> list[int]:
    """The ids of this run's tracking comments that still say working, among
    a thread's comments (`issues`) or a PR's review comments (`pulls`).
    """
    lines = run(
        "gh", "api", f"repos/{env['GITHUB_REPOSITORY']}/{kind}/{number}/comments?per_page=100", "--paginate",
        "--jq", ".[] | {id, user: (.user.id | tostring), body} | tojson",
    )
    link = f"({env['RUN_URL']})"
    found = (json.loads(line) for line in lines.splitlines() if line)
    return [
        int(each["id"]) for each in found
        if each["user"] == env["CLAUDE_APP_BOT_ID"] and link in each["body"] and STILL_WORKING.search(each["body"])
    ]


def close_tracking(run: Run, env: Env, numbers: list[str], pr: str) -> None:
    """Replace this run's tracking comments that still say working. Best
    effort: one left saying so costs only the owner a look.
    """
    if not env.get("CLAUDE_APP_BOT_ID", "") or not env.get("RUN_URL", ""):
        return
    for number in numbers:
        for kind in ("issues", "pulls"):
            try:
                for comment_id in stale_tracking(run, env, kind, number):
                    run(
                        "gh", "api", "--method", "PATCH",
                        f"repos/{env['GITHUB_REPOSITORY']}/{kind}/comments/{comment_id}",
                        "-f", f"body={how_ended(run, env, pr)}",
                    )
            except (KeyError, TypeError, ValueError, subprocess.CalledProcessError) as error:
                # An issue's number has no review comments to list.
                print(f"Left the tracking comments of {kind}/{number}: {getattr(error, 'stderr', '') or error}")


def main(env: Env = os.environ, run: Run = sh) -> int:
    """Save the work in the checkout and the related repositories, and tidy the threads."""
    failed, pr = False, ""
    try:
        pr = finish_checkout(env, run)
    except subprocess.CalledProcessError as error:
        print(f"::error::Could not save the checkout's work: {(error.stderr or '').strip()[:300]}")
        failed = True
    saved = []
    for name, path in siblings(env):
        try:
            if url := finish_sibling(name, path, env, run):
                saved.append(url)
        except subprocess.CalledProcessError as error:
            print(f"::error::Could not save the work in {name}: {(error.stderr or '').strip()[:300]}")
            failed = True
    if saved and env["OUTCOME"] != "success":
        note = "Its work in the related repositories: " + ", ".join(saved)
        run("gh", "pr" if pr else "issue", "comment", pr or env["NUMBER"], "--body", note)
    numbers = list(dict.fromkeys([env["NUMBER"], *([pr.rstrip("/").rsplit("/", 1)[-1]] if pr else [])]))
    close_tracking(run, env, numbers, pr)
    for number in numbers:
        if hidden := tidy(run, env, number):
            print(f"Hid {hidden} outdated comment(s) on #{number}.")
    return 1 if failed else 0


# One job's end from top to bottom, in the order the module says: split up, the order would be harder to follow.
def finish_checkout(env: Env, run: Run) -> str:  # noqa: C901
    """Push what the job left in the checkout; its PR's URL, if any."""
    outcome, number, default = env["OUTCOME"], env["NUMBER"], env["DEFAULT_BRANCH"]
    run("git", "config", "user.name", env["BOT_NAME"])
    run("git", "config", "user.email", env["BOT_EMAIL"])

    def git(*argv: str) -> str:
        return run("git", *argv)

    branch, midway = checked_out(git)
    work = ()
    if on_a_pr(env):
        run("git", "reset", "-q", "--", *RESTORED)
        work = ("--", ".", *(f":(exclude){path}" for path in RESTORED))
    dirty = run("git", "status", "--porcelain", *work)

    def ahead() -> str:
        return run("git", "log", "--oneline", f"origin/{default}..HEAD")

    if not branch or (branch == default and (dirty or ahead())):
        branch = f"wip/{number}-interrupted-{env['GITHUB_RUN_ID']}"
    if dirty:
        run("git", "add", "-A", *work)
        run("git", "commit", "--no-verify", "-m", f"WIP: interrupted ({outcome}), work in progress on #{number}")

    pr = run("gh", "pr", "list", "--head", branch, "--state", "open", "--json", "url", "--jq", ".[0].url // empty")
    if not ahead():
        went_on = bool(pr) and settle(run, pr, outcome, env)
        if outcome != "success" and not env.get("WAITING", "") and not went_on:
            note = f"Stopped ({outcome}) before changing anything. [Job run]({env['RUN_URL']})"
            run("gh", "pr" if pr else "issue", "comment", pr or number, "--body", note)
        return pr

    if pr and unpushed(git, branch):
        to_draft(run, pr)
    earlier, its_head = ("", "") if pr else earlier_pr(run, branch)
    if earlier and its_head == git("rev-parse", "HEAD"):
        # The branch's PR was merged or closed while the job went on, and
        # the job left nothing past its head: nothing to push or open, and
        # a push would bring back a branch the merge deleted.
        print(f"{branch} is at the head of {earlier}, which is no longer open: nothing pushed, no draft opened.")
        return earlier
    pushed = push(git, branch, env["GITHUB_RUN_ID"], midway)
    if pushed != branch:
        if pushed:
            run("gh", "pr" if pr else "issue", "comment", pr or number, "--body", rescued_note(branch, pushed, env["RUN_URL"], midway))
        if pr:
            settle(run, pr, outcome, env)
        return pr
    if not pr:
        text = body(number, outcome, env["LEVEL"], not on_a_pr(env) and parted(run, number), earlier)
        create = ["gh", "pr", "create", "--head", branch, "--label", env["LEVEL"], "--body", text]
        pr = create_pr(run, create, f"WIP: #{number}, interrupted")
    if not settle(run, pr, outcome, env) and outcome != "success" and not env.get("WAITING", ""):
        note = (
            f"Stopped ({outcome}). The work so far is on this PR; comment `@{BOT} continue` to go on. "
            f"[Job run]({env['RUN_URL']})"
        )
        run("gh", "pr", "comment", pr, "--body", note)
    return pr


def cli(argv: list[str], env: Env = os.environ, run: Run = sh) -> int:
    """`go-on <number> <why> [--unrun]` for the queue, or the job's end with no arguments."""
    unrun = argv[3:] == ["--unrun"]
    words = argv[:3] if unrun else argv
    if len(words) == 3 and words[0] == "go-on" and words[1].isdigit():  # noqa: PLR2004  (the command, number and why)
        return resume(words[1], words[2], env, run, unrun)
    if argv:
        print("usage: claude-job-finish [go-on <number> <why> [--unrun]]", file=sys.stderr)
        return 2
    return main(env, run)


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
