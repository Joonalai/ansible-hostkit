#!/usr/bin/python3 -I
"""Wait for a PR's checks, and say what failed.

    claude-job-checks <number> [-R owner/name]    wait, and print the result
    claude-job-checks <number> --now              print what the checks say now, without waiting
    claude-job-checks <number> --rerun            wait for all, asking once for a rerun of what failed
    claude-job-checks --hook                      Claude Code's PreToolUse hook
    claude-job-checks --waiting <number>          a step's: has someone asked since
    claude-job-checks --ready <pr>                claude-job-finish's: the hook's gate, then ready
    claude-job-checks --rerun-asked [<number>]    the rerun job's: rerun what the lead asked for

A job's turn ends at its last push, long before CI has said anything, so
nothing would otherwise look at it. The lead runs this after that push. It
polls until every check on the PR's head has finished, or one has failed or
been cancelled while others still run, so that the lead starts on it at
once; never before SETTLE, in which a push's checks appear, and up to nine
minutes so that one call fits Claude Code's longest Bash timeout. It prints
each failed check with the end of its log, whether the same check fails on
the base too, and which still run. With `--rerun`, as for `--ready`, it
waits for them all. In a job, the wait also ends by the part's stop
time, which claude-job-level and claude-job-part leave in $RUNNER_TEMP,
and says that time is up: a lead that waited past it was cut off at the
part's limit, once with its PR still to finish. A job's own run is left out, since on a review event GitHub lists it
among the PR's checks and it could only ever be running.

It exits 0 when nothing failed, or there are no checks; 1 when one failed,
whether or not others still run; 2 when GitHub would not say; and 3 when
they are still running and none has failed, or, with `--rerun`, whenever
any still runs.

With `--rerun`, which the lead adds for a failure it believes is not its
change's, it asks for the failed checks' workflow runs to be rerun, once
per head sha: a comment with a `rerun-asked` mark, the sha, the checks and
their runs. The lead then ends its job stopped, the queue continues it,
and the next job waits for the checks again: while the PR's newest ask
names the head with no `rerun-done` mark after it, waiting first waits
for that mark, LIMIT in all, since the queue may start the next job
before the rerun job has run. A head asked about gets no second ask, and
the second failure is the owner's, unless the `rerun-done` mark says none
could be rerun: that spent nothing, and the lead may ask again. Before
this each flaky test waited for the owner, often overnight.

The lead does not rerun anything itself: rerunning needs Actions: write,
which on the App's token, held by the lead for the whole job, would rerun
any run, a release among them, and dispatch any workflow wherever the App
is installed. `--rerun-asked` is the shared workflow's `rerun` job's,
on every open PR of the App's bot, since the job started on an issue
knows no PR, or on the one numbered, after the `claude` job, which runs no Claude and none of the PR's
code. It reruns with that job's own GITHUB_TOKEN, passed as RERUN_TOKEN,
and only when the PR's newest `rerun-asked` comment is the App's bot's,
at the PR's head, with no `rerun-done` mark at that head since, and none
at all that reran something; and of the runs it names, only those at the
head, on `pull_request`, that failed, were cancelled or timed out. A failed
one has its failed jobs rerun, and the others are rerun whole, which is
sure to include the job that was cut off.
It ends with one comment with the `rerun-done` mark, and always exits 0:
a rerun it could not make leaves the next lead a failure it sees as
before.

As the hook it lets every command through except `gh pr ready`, which it
blocks, exit 2, unless the named PR merges with its base and its checks
have all finished and none failed. A branch only behind its base passes:
asking for its head sent every queued PR round again after each merge, so
the owner accepts that green was tested against a slightly older base. It
reads GitHub's `mergeable`, which says nothing for a while after a push,
so it asks again a few times, and then lets the checks decide. Anything it
cannot read is a refusal, so a PR it cannot vouch for stays a draft, which
is the visible way to be wrong. A `--undo` passes.

The hook also blocks it while someone on the allow-list has asked for more
on the PR since this job's run was created: a `@<bot>` comment, review
or review comment. That comment started a job of its own, waiting behind
this one in the same concurrency group, and a PR marked ready over it reads
as done when it is not. A job that started hours after it was asked for,
as one waiting for a runner does, saw the comment in its prompt, and still
did only what it was started for.

On a PR whose labels say it is full, or review with the UI label, the
hook also refuses it unless the description has a "Tried" section whose
summary starts `Tried: ✅ passed, at <sha>`, and the PR's head changes
nothing since that sha outside what a tester does not try, `docs/` and
Markdown. Where the lead forgets the tester's pass, or changes code after
it, as a rebase whose conflict it resolved does, the PR stays a draft. A
sha that an amend or a rebase has taken off the branch is no ancestor of
the head, so then what the PR changes against its base is compared, at the
sha and now: each file's added and removed lines, status and previous
name, and the blob where GitHub gives no patch. It
compares on GitHub, the PR's head as pushed, since that is what is marked
ready and a linked PR's checkout is not the hook's.

`--ready <pr>` is the hook's gate for claude-job-finish, on a draft whose
lead wrote done and ran out of time before `gh pr ready`: it waits for the
checks as the plain command does, then marks the PR ready when the hook
would let it through, and otherwise prints the hook's
reason, without the advice to the lead, and exits 1, or 3 when the reason
is that someone asked for more.

`--waiting` is the same question as a step's, for a rebase the bot asked
for itself, which the workflow skips when someone has asked since: their
job comes next and rebases as it works. It writes `waiting=true` or
`waiting=false` to $GITHUB_OUTPUT and exits 0, `false` too when it cannot
read, so the rebase runs as it would have.

It reads GITHUB_REPOSITORY, GITHUB_WORKFLOW, GITHUB_RUN_ID and
CLAUDE_ALLOWED_IDS from the environment, which every step and Claude itself
get. gh finds its token in GH_TOKEN, which needs Actions, Checks and
Commit statuses: read, on the App, Issues and Pull requests: read, and
Issues: write for the rerun's comments; `--rerun-asked` reads
CLAUDE_APP_BOT_ID, and RERUN_TOKEN, the rerun job's token, the only one
with Actions: write.

Standard library only, on the image's python3.
"""

import contextlib
import fnmatch
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from typing import Any, TextIO, cast

# The bot's name, the consumer's: what a comment mentions to start a job,
# and what the labels and the workflow's own marks begin with. The runner's
# unit sets it. Letters, digits and dashes only, since it goes into patterns.
BOT = os.environ.get("CLAUDE_BOT") or "claude"
if not re.fullmatch(r"[A-Za-z0-9-]+", BOT):
    raise SystemExit(f"CLAUDE_BOT is not a name: {BOT!r}")

POLL = 15
# A workflow's checks appear some seconds after the push, and one that has
# appeared and passed says nothing of those still to come.
SETTLE = 30
LIMIT = 540
# Where claude-job-level and claude-job-part leave the part's stop time.
STOP = "claude-part-stop"
TAIL = 40
READY = re.compile(r"(?:^|[;&|(\n])\s*gh\s+pr\s+ready\b([^;&|)\n]*)")
PULL = re.compile(r"github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
JOB = re.compile(r"/runs/(\d+)/job/(\d+)")
STAMP = re.compile(r"^\S*\d{4}-\d\d-\d\dT[\d:.]+Z\s?")
# Lower case, as the bodies it is looked for in are made.
MENTION = f"@{BOT}".lower()
FIX = "Fix what you can. What stays red stays a draft: say which check and why in your comment."
# Where someone can ask on a PR, and when each says it was written.
# How the refusal begins when someone has asked for more, and what --ready
# exits with then: that comment's job is already waiting, so
# claude-job-finish starts none of its own over it.
ASKED_MORE = "since this job started, the user asked for more on"
ASKED_EXIT = 3
# How often, and how far apart, GitHub is asked whether a PR merges.
TRIES, WAIT = 4, 5
# What GitHub's `mergeable` can say.
MERGEABLE = ("MERGEABLE", "CONFLICTING", "UNKNOWN")
# `--waiting` and the PR's number.
WAITING_ARGUMENTS = 2

# What the tester's pass needs no repeat for: a path changed since it, as
# GitHub names it, that matches one of these.
UNTRIED = ("docs/*", "*.md")
# The "Tried" section's summary when the tester passed, and its sha.
TRIED = re.compile(r"<summary>\s*(?:<b>\s*)?Tried:\s*(?:</b>\s*)?✅ passed, at ([0-9a-f]{7,40})\b")
# GitHub's compare lists at most this many files, so a list this long may hide more.
COMPARE_FILES = 300
# What is read of a compare.
COMPARED = "{status, files: [.files[]? | {filename, previous_filename, status, sha, patch}]}"
# A compare's status when its first end is an ancestor of its second.
ANCESTOR = ("ahead", "identical")
# How many of the changed paths a refusal names: enough to say which.
SHOWN = 5

# The marks of a rerun asked for and one made, each followed by the head's sha.
ASKED = f"<!-- {BOT}:rerun-asked "
REDONE = f"<!-- {BOT}:rerun-done "
RUN_LINK = re.compile(r"/actions/runs/(\d+)")
# What the rerun-done mark says in place of the runs when it reran none.
NOTHING = "none could be"
# The conclusions a run is rerun for.
RERUNNABLE = ("failure", "cancelled", "timed_out")

ASKING = [("issues/{n}/comments", "created_at"), ("pulls/{n}/reviews", "submitted_at"), ("pulls/{n}/comments", "created_at")]


# gh, giving how it ended and what it printed.
type Run = Callable[..., subprocess.CompletedProcess[str]]
# A check as `gh pr checks --json` prints it.
type Check = dict[str, Any]


# The name says what it is about, and the tests know it by this one.
class Unreadable(Exception):  # noqa: N818
    """GitHub would not say, or said what cannot be read."""


def sh(*argv: str, token: str | None = None) -> subprocess.CompletedProcess[str]:
    """A command as it ended, failed or not: the caller reads what it
    printed. token, when given, is gh's in place of GH_TOKEN, in the
    environment and never an argument.
    """
    env = None if token is None else {**os.environ, "GH_TOKEN": token}
    return subprocess.run(argv, check=False, capture_output=True, text=True, env=env)


def read(number: str, repo: str, env: Mapping[str, str], run: Run = sh) -> list[Check]:
    """The PR's checks, without the job's own. Empty when it has none."""
    done = run("gh", "pr", "checks", number, "-R", repo, "--json", "name,bucket,link,workflow")
    if "no checks reported" in done.stderr:
        return []
    try:
        checks = json.loads(done.stdout)
    except ValueError:
        raise Unreadable((done.stderr or done.stdout).strip()[:300]) from None
    return [check for check in checks if check.get("workflow") != env.get("GITHUB_WORKFLOW")]


def failed(checks: list[Check]) -> list[Check]:
    """Those that failed or were cancelled."""
    return [check for check in checks if check["bucket"] in ("fail", "cancel")]


def running(checks: list[Check]) -> list[Check]:
    """Those that have not finished."""
    return [check for check in checks if check["bucket"] == "pending"]


def label(check: Check) -> str:
    """The check's name, after its workflow's when it has one."""
    return f"{check['workflow']} / {check['name']}" if check.get("workflow") else cast("str", check["name"])


def log_tail(check: Check, repo: str, run: Run = sh) -> str:
    """The end of a failed check's log, or why there is none to show."""
    found = JOB.search(check.get("link") or "")
    if not found:
        return "(no log: the check is not a workflow's)"
    done = run("gh", "run", "view", found[1], "--job", found[2], "--log-failed", "-R", repo)
    if done.returncode:
        return f"(log unreadable: {done.stderr.strip()[:200]})"
    lines = [STAMP.sub("", line.split("\t")[-1])[:300] for line in done.stdout.splitlines()]
    return "\n".join(lines[-TAIL:])


def failing_on_base(number: str, repo: str, run: Run = sh) -> set[str]:
    """Best effort: what is red on the base says only where a failure began."""
    done = run("gh", "pr", "view", number, "-R", repo, "--json", "baseRefOid", "--jq", ".baseRefOid")
    if done.returncode:
        return set()
    done = run(
        "gh", "api", f"repos/{repo}/commits/{done.stdout.strip()}/check-runs?per_page=100",
        "--jq", '[.check_runs[] | select(.conclusion == "failure") | .name]',
    )
    try:
        return set(json.loads(done.stdout))
    except ValueError:
        return set()


# One argument more than the rules like: the clock and the sleep are the tests' to replace.
def rerun_pending(number: str, repo: str, env: Mapping[str, str], run: Run = sh) -> str | None:
    """The head's sha when the PR's newest ask of the bot's names it and no
    rerun-done mark at it follows, or None. Best effort: what cannot be
    read is None, and the checks are read as they are.
    """
    bot = env.get("CLAUDE_APP_BOT_ID", "")
    try:
        sha = head_of(number, repo, run)
        comments = bodies(number, repo, run)
    except Unreadable:
        return None
    asks = [at for at, (user, _, body) in enumerate(comments) if ASKED in body and (not bot or user == bot)]
    if not asks or f"{ASKED}{sha} -->" not in comments[asks[-1]][2]:
        return None
    if any(f"{REDONE}{sha} -->" in body for _, _, body in comments[asks[-1] + 1:]):
        return None
    return sha


def wait(  # noqa: PLR0913, PLR0917
    number: str,
    repo: str,
    env: Mapping[str, str],
    run: Run = sh,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], object] = time.sleep,
    *,
    fail_fast: bool = False,
    limit: float = LIMIT,
) -> list[Check]:
    """The checks once they have finished, or, with fail_fast, once one has
    failed, or as they are at the limit: after a rerun asked for at the head
    is made, SETTLE more, LIMIT in all, or the shorter limit given.
    """
    start = clock()
    while (pending := rerun_pending(number, repo, env, run)) is not None:
        if clock() - start >= limit:
            print(f"The rerun asked for at {pending[:7]} was not made, so the checks are read as they are.\n")
            break
        sleep(POLL)
    settled_from = clock()
    while True:
        checks = read(number, repo, env, run)
        settled = clock() - settled_from >= SETTLE
        over = not running(checks) or (fail_fast and failed(checks))
        if clock() - start >= limit or (settled and over):
            return checks
        sleep(POLL)


def result(number: str, repo: str, checks: list[Check], run: Run = sh) -> int:
    """Print what failed, what still runs or that all passed, and give the exit code for it."""
    red, unfinished = failed(checks), running(checks)
    base = failing_on_base(number, repo, run) if red else set()
    for check in red:
        where = " (also failing on the base)" if check["name"] in base else ""
        print(f"FAILED: {label(check)}{where}\n{check.get('link', '')}\n{log_tail(check, repo, run)}\n")
    if unfinished:
        print("Still running: " + ", ".join(label(check) for check in unfinished))
    if red:
        return 1
    if unfinished:
        return 3
    if checks and all(check["bucket"] == "skipping" for check in checks):
        print(
            f"Skipped: all {len(checks)} checks, so CI has tried nothing yet. A repository may run"
            " them only once the PR is ready: after `gh pr ready`, run claude-job-checks again.",
        )
    else:
        print(f"Passed: all {len(checks)} checks." if checks else "This PR has no checks.")
    return 0


def named(arguments: str, env: Mapping[str, str]) -> tuple[str | None, str]:
    """The number and repository a `gh pr ready` names."""
    words = arguments.split()
    repo, number = env.get("GITHUB_REPOSITORY", ""), None
    # Each word with the one before it, which is one more than there are words.
    for before, word in zip(["", *words], words, strict=False):
        if before in ("-R", "--repo"):
            repo = word
        elif word.isdigit():
            number = word
        elif url := PULL.search(word):
            repo, number = str(url[1]), str(url[2])
    return number, repo


def mergeable(number: str, repo: str, run: Run = sh, sleep: Callable[[float], object] = time.sleep) -> tuple[str, str]:
    """The PR's base branch, and what GitHub says of merging the two, asked
    again while it says UNKNOWN.
    """
    for attempt in range(TRIES):
        if attempt:
            sleep(WAIT)
        done = run("gh", "pr", "view", number, "-R", repo, "--json", "baseRefName,mergeable")
        try:
            pr = json.loads(done.stdout)
            base, said = pr["baseRefName"], pr["mergeable"]
        except (ValueError, KeyError, TypeError):
            raise Unreadable((done.stderr or done.stdout).strip()[:300]) from None
        if done.returncode or said not in MERGEABLE:
            raise Unreadable((done.stderr or done.stdout).strip()[:300])
        if said != "UNKNOWN":
            break
    return cast("str", base), cast("str", said)


def asked_since(number: str, repo: str, env: Mapping[str, str], run: Run = sh) -> list[str]:
    """The links of what someone on the allow-list asked of the bot on the
    PR since this job's run was created, oldest first.
    """
    try:
        allowed = {str(each) for each in json.loads(env["CLAUDE_ALLOWED_IDS"])}
        own = env["GITHUB_REPOSITORY"]
        done = run("gh", "api", f"repos/{own}/actions/runs/{env['GITHUB_RUN_ID']}", "--jq", ".created_at")
    except (KeyError, ValueError, TypeError) as error:
        raise Unreadable(f"no {error} in the environment") from None
    since = done.stdout.strip()
    if done.returncode or not since:
        raise Unreadable((done.stderr or done.stdout).strip()[:300])
    found = []
    for path, at in ASKING:
        done = run(
            "gh", "api", f"repos/{repo}/{path.format(n=number)}?per_page=100", "--paginate",
            "--jq", f".[] | {{user: .user.id, at: .{at}, url: .html_url, body}} | tojson",
        )
        if done.returncode:
            raise Unreadable((done.stderr or done.stdout).strip()[:300])
        for line in done.stdout.splitlines():
            try:
                each = json.loads(line)
            except ValueError:
                raise Unreadable(line[:300]) from None
            if (
                str(each.get("user")) in allowed and (each.get("at") or "") > since
                and MENTION in (each.get("body") or "").lower()
            ):
                found.append((each["at"], each.get("url") or ""))
    return [url for _, url in sorted(found)]


def refusal(
    arguments: str,
    env: Mapping[str, str],
    run: Run = sh,
    fix: str = FIX,
    sleep: Callable[[float], object] = time.sleep,
) -> str | None:
    """Why the PR a `gh pr ready` names may not be marked ready, or None.
    fix is what the lead is told to do about red or unfinished checks.
    """
    if "--undo" in arguments.split():
        return None
    number, repo = named(arguments, env)
    if number is None:
        return f"name the PR: `gh pr ready <number>`, with `-R <owner>/<repo>` for a linked PR. {FIX}"
    try:
        asked = asked_since(number, repo, env, run)
    except Unreadable as error:
        return f"whether anyone asked for more on {repo}#{number} since this job started could not be read ({error})."
    if asked:
        return (
            f"{ASKED_MORE} {repo}#{number}: {' '.join(asked)}. "
            "That started a job of its own, which comes after this one, so leave the PR a draft and "
            "say in your comment that the next job takes what was asked."
        )
    reason = unready(number, repo, env, run, sleep)
    if reason is not None:
        return f"{reason} {fix}".strip()
    return untried(number, repo, run)


def unready(
    number: str, repo: str, env: Mapping[str, str], run: Run = sh, sleep: Callable[[float], object] = time.sleep,
) -> str | None:
    """Why the PR's branch or checks are not ready, or None."""
    try:
        base, said = mergeable(number, repo, run, sleep)
    except Unreadable as error:
        return f"whether {repo}#{number} conflicts with its base could not be read ({error})."
    if said == "CONFLICTING":
        return (
            f"{repo}#{number} conflicts with `{base}`: `git fetch origin {base}`, "
            f"`git rebase origin/{base}`, run the tests, push, and wait for the checks with "
            f"`claude-job-checks {number} -R {repo}` before marking it ready."
        )
    try:
        checks = read(number, repo, env, run)
    except Unreadable as error:
        return f"the checks of {repo}#{number} could not be read ({error})."
    red, unfinished = failed(checks), running(checks)
    if red:
        return f"{repo}#{number} has failing checks: {', '.join(map(label, red))}."
    if unfinished:
        return f"the checks of {repo}#{number} are still running; wait with `claude-job-checks {number} -R {repo}`."
    return None


def tried_level(labels: set[str]) -> str | None:
    """The level whose PR needs the tester's pass, as its labels say, or None."""
    if f"{BOT}:full" in labels:
        return f"{BOT}:full"
    if {f"{BOT}:review", f"{BOT}:ui"} <= labels:
        return f"{BOT}:review with {BOT}:ui"
    return None


def compare(ends: str, repo: str, run: Run = sh) -> tuple[str, list[dict[str, str | None]]]:
    """The status and files of GitHub's compare of the ends, `base...head`."""
    done = run("gh", "api", f"repos/{repo}/compare/{ends}", "--jq", COMPARED)
    try:
        found = json.loads(done.stdout)
        status = str(found["status"])
        files = cast("list[dict[str, str | None]]", list(found["files"]))
    except (ValueError, KeyError, TypeError):
        raise Unreadable((done.stderr or done.stdout).strip()[:300]) from None
    if done.returncode:
        raise Unreadable((done.stderr or done.stdout).strip()[:300])
    return status, files


def own_change(file: Mapping[str, str | None]) -> tuple[object, ...]:
    """What a compare says a file's change is, wherever in the file it
    landed: the added and removed lines, without hunk headers and context,
    or the blob's sha when GitHub gives no patch.
    """
    patch = file.get("patch")
    if patch is None:
        content: object = file.get("sha")
    else:
        content = [line for line in patch.split("\n") if line.startswith(("+", "-", "\\"))]
    return file.get("status"), file.get("previous_filename"), content


def differing(
    then: list[dict[str, str | None]], now: list[dict[str, str | None]],
) -> list[dict[str, str | None]]:
    """The files whose change is not the same in both lists, as each has them."""
    before = {file["filename"]: file for file in then}
    after = {file["filename"]: file for file in now}
    found = []
    for name in dict.fromkeys([*before, *after]):
        old, new = before.get(name), after.get(name)
        if old is None or new is None or own_change(old) != own_change(new):
            found.extend(file for file in (old, new) if file is not None)
    return found


def changed_since(sha: str, head: str, base: str, repo: str, run: Run = sh) -> list[str]:
    """The paths the head changes since the sha that a tester would try, a
    rename's old path among them. When the sha is no ancestor of the head,
    after an amend or a rebase, a compare of the two would list all the PR
    changes, so what the PR changes against its base, then and now, is
    compared.
    """
    status, files = compare(f"{sha}...{head}", repo, run)
    if status in ANCESTOR:
        longest = len(files)
    else:
        then = compare(f"{base}...{sha}", repo, run)[1]
        now = compare(f"{base}...{head}", repo, run)[1]
        longest = max(len(then), len(now))
        files = differing(then, now)
    if longest >= COMPARE_FILES:
        return [f"{longest} files or more"]
    named_by = (path for file in files for path in (file["filename"], file.get("previous_filename")))
    paths = dict.fromkeys(path for path in named_by if path is not None)
    return [path for path in paths if not any(fnmatch.fnmatch(path, each) for each in UNTRIED)]


def untried(number: str, repo: str, run: Run = sh) -> str | None:
    """Why the PR lacks the tester's pass its level needs, or None."""
    done = run("gh", "pr", "view", number, "-R", repo, "--json", "labels,body,headRefOid,baseRefName")
    try:
        pr = json.loads(done.stdout)
        labels = {label["name"] for label in pr["labels"]}
        body, head, base = pr["body"] or "", pr["headRefOid"], pr["baseRefName"]
    except (ValueError, KeyError, TypeError):
        return f"whether {repo}#{number} needs the tester's pass could not be read ({(done.stderr or done.stdout).strip()[:300]})."
    level = tried_level(labels)
    if level is None:
        return None
    no_preview = "With no preview, leave it a draft at `Status: asked: <what the preview needs>`."
    found = TRIED.search(body)
    if not found:
        return (
            f'{repo}#{number} is at {level}, and its description has no "Tried" section whose summary starts '
            f"`Tried: ✅ passed, at <sha>`: call `tester` for its full pass first. {no_preview}"
        )
    sha = found[1]
    try:
        changed = changed_since(sha, head, base, repo, run)
    except Unreadable as error:
        return f"what {repo}#{number} changed since the tester's pass at {sha} could not be read ({error})."
    if changed:
        shown = ", ".join(changed[:SHOWN]) + (", …" if len(changed) > SHOWN else "")
        return (
            f"{repo}#{number} changed code since the tester's pass at {sha}: {shown}. Call `tester-check` on "
            'what the diff touches, and write its commit in the "Tried" summary. After a rebase with no '
            'conflict in which you changed no file, write the new head there instead, with "rebased, '
            f'unchanged" beside it. {no_preview}'
        )
    return None


def hook(env: Mapping[str, str], stdin: TextIO, run: Run = sh) -> int:
    """Block a command that marks a PR ready before it is, and let every other through."""
    try:
        command = json.load(stdin).get("tool_input", {}).get("command", "")
    except ValueError:
        return 0
    for arguments in READY.findall(command):
        reason = refusal(arguments, env, run)
        if reason is not None:
            print(f"Blocked: {reason}", file=sys.stderr)
            return 2
    return 0


def waiting(number: str, env: Mapping[str, str], run: Run = sh) -> int:
    """The step's answer, in $GITHUB_OUTPUT. Always 0: a rebase it cannot
    vouch for skipping runs as it would have.
    """
    try:
        asked = asked_since(number, env.get("GITHUB_REPOSITORY", ""), env, run)
    except Unreadable as error:
        print(f"::warning::Whether anyone asked on #{number} since could not be read, so the job goes on: {error}")
        asked = []
    if asked:
        print(f"::notice::Asked for since this job's run was created, so that job does it: {' '.join(asked)}")
    if output := env.get("GITHUB_OUTPUT", ""):
        with open(output, "a") as file:
            file.write(f"waiting={'true' if asked else 'false'}\n")
    return 0


def head_of(number: str, repo: str, run: Run = sh) -> str:
    """The PR's head commit."""
    done = run("gh", "pr", "view", number, "-R", repo, "--json", "headRefOid", "--jq", ".headRefOid")
    sha = done.stdout.strip()
    if done.returncode or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise Unreadable((done.stderr or done.stdout).strip()[:300])
    return sha


def bodies(number: str, repo: str, run: Run = sh) -> list[tuple[str, str, str]]:
    """The PR's comments, oldest first, as (author's id, link, body)."""
    done = run(
        "gh", "api", f"repos/{repo}/issues/{number}/comments?per_page=100", "--paginate",
        "--jq", ".[] | {user: .user.id, url: .html_url, body} | tojson",
    )
    if done.returncode:
        raise Unreadable((done.stderr or done.stdout).strip()[:300])
    found = []
    for line in done.stdout.splitlines():
        try:
            each = json.loads(line)
        except ValueError:
            raise Unreadable(line[:300]) from None
        found.append((str(each.get("user")), str(each.get("url") or ""), str(each.get("body") or "")))
    return found


def rerun_of(sha: str, comments: list[tuple[str, str, str]]) -> list[str]:
    """The links of the rerun-done marks at the sha that reran something."""
    return [url for _, url, body in comments if f"{REDONE}{sha} -->" in body and NOTHING not in body]


def used(sha: str, comments: list[tuple[str, str, str]]) -> str | None:
    """The link of the comment that used up the head's one rerun, or None:
    a rerun-done mark that reran something, or an ask not yet answered. An
    ask answered with nothing rerun used up nothing.
    """
    reran = rerun_of(sha, comments)
    if reran:
        return reran[0]
    asks = [at for at, (_, _, body) in enumerate(comments) if f"{ASKED}{sha} -->" in body]
    if asks and not any(f"{REDONE}{sha} -->" in body for _, _, body in comments[asks[-1] + 1:]):
        return comments[asks[-1]][1]
    return None


def ask_rerun(number: str, repo: str, checks: list[Check], run: Run = sh) -> None:
    """Ask the workflow's rerun job for the failed checks' runs, once per
    head sha, and print what the lead does next.
    """
    sha = head_of(number, repo, run)
    earlier = used(sha, bodies(number, repo, run))
    if earlier is not None:
        print(
            f"A rerun was asked for at {sha[:7]} already: {earlier}, and what fails after it is not rerun "
            "again: it is the owner's. Set `Status: asked: <the check>`, linking that comment and the failure below.\n",
        )
        return
    runs: dict[str, str] = {}
    for check in failed(checks):
        link = check.get("link") or ""
        if found := JOB.search(link):
            runs[found[1]] = link[: found.start()] + f"/runs/{found[1]}"
    if not runs:
        print("Nothing to rerun: no failed check is a workflow run.\n")
        return
    names = ", ".join(label(check) for check in failed(checks))
    body = (
        f"{ASKED}{sha} -->\nAsking for a rerun of the failed jobs once at {sha[:7]}, as not this change's: "
        f"{names}. A second failure at this head is the owner's. Runs: {' '.join(runs.values())}"
    )
    posted = run("gh", "api", f"repos/{repo}/issues/{number}/comments", "-f", f"body={body}")
    if posted.returncode:
        print(f"Asking for the rerun failed: {(posted.stderr or posted.stdout).strip()[:300]}\n")
        return
    print(
        f"Asked for a rerun at {sha[:7]}: {' '.join(runs.values())}. The workflow's rerun job makes it after "
        "this job. End this job with `Status: stopped: the failed checks are rerun once`: the queue continues "
        "it, and the next job waits for the checks again.\n",
    )


def rerun_made(number: str, repo: str, env: Mapping[str, str], run: Run = sh) -> list[str]:
    """Rerun what the bot's newest ask at the head names, and mark it done;
    the runs it reran.
    """
    bot, token = env.get("CLAUDE_APP_BOT_ID", ""), env.get("RERUN_TOKEN", "")
    if not bot or not token:
        raise Unreadable("no CLAUDE_APP_BOT_ID or RERUN_TOKEN in the environment")
    sha = head_of(number, repo, run)
    comments = bodies(number, repo, run)
    asks = [(at, user, body) for at, (user, _, body) in enumerate(comments) if ASKED in body]
    if not asks or asks[-1][1] != bot or f"{ASKED}{sha} -->" not in asks[-1][2]:
        print(f"#{number}: no rerun asked for by the bot at {sha[:7]}.")
        return []
    at, _, ask = asks[-1]
    answered = any(f"{REDONE}{sha} -->" in body for _, _, body in comments[at + 1:])
    if answered or rerun_of(sha, comments):
        print(f"#{number}: the rerun at {sha[:7]} was made already.")
        return []
    reran = []
    for run_id in dict.fromkeys(RUN_LINK.findall(ask)):
        done = run("gh", "api", f"repos/{repo}/actions/runs/{run_id}", "--jq", "{head_sha, event, conclusion, html_url}")
        try:
            info = json.loads(done.stdout)
        except ValueError:
            info = {}
        conclusion = info.get("conclusion")
        if done.returncode or (info.get("head_sha"), info.get("event")) != (sha, "pull_request") or conclusion not in RERUNNABLE:
            print(
                f"::warning::Run {run_id} is not a failed, cancelled or timed out pull_request run at {sha[:7]}, "
                "so it is not rerun.",
            )
            continue
        failed_only = ["--failed"] if conclusion == "failure" else []
        made = run("gh", "run", "rerun", run_id, *failed_only, "-R", repo, token=token)
        if made.returncode:
            print(f"::warning::Run {run_id} could not be rerun: {(made.stderr or made.stdout).strip()[:300]}")
            continue
        reran.append(str(info.get("html_url") or run_id))
    said = " ".join(reran) if reran else NOTHING
    body = f"{REDONE}{sha} -->\nReran the failed jobs at {sha[:7]}: {said}."
    posted = run("gh", "api", f"repos/{repo}/issues/{number}/comments", "-f", f"body={body}")
    if posted.returncode:
        print(f"::warning::The rerun's comment failed: {(posted.stderr or posted.stdout).strip()[:300]}")
    print(f"#{number}: reran {said}.")
    return reran


def bot_pulls(repo: str, env: Mapping[str, str], run: Run = sh) -> list[str]:
    """The numbers of the open PRs the App's bot opened, as claude-job-queue
    finds them: by its id, which the bot's login need not match the name of.
    """
    done = run(
        "gh", "api", f"repos/{repo}/pulls?state=open&per_page=100", "--paginate",
        "--jq", ".[] | [.number, .user.id] | @tsv",
    )
    if done.returncode:
        raise Unreadable((done.stderr or done.stdout).strip()[:300])
    bot = env.get("CLAUDE_APP_BOT_ID", "")
    return [number for number, user in (line.split("\t") for line in done.stdout.splitlines() if line) if user == bot]


def rerun_asked(number: str | None, env: Mapping[str, str], run: Run = sh) -> int:
    """The rerun job's step, on the numbered PR or every open one of the
    bot's. Always 0: what it could not rerun, the next lead sees failing as
    before, and one PR's trouble stops none of the others.
    """
    repo = env.get("GITHUB_REPOSITORY", "")
    numbers = [number] if number is not None else []
    if number is None:
        try:
            numbers = bot_pulls(repo, env, run)
        except Unreadable as error:
            print(f"::warning::The bot's open PRs could not be listed, so nothing is rerun: {error}")
    for each in numbers:
        try:
            rerun_made(each, repo, env, run)
        except Unreadable as error:
            print(f"::warning::The rerun asked for on #{each} could not be read, so nothing is rerun there: {error}")
    return 0


def ready(
    pr: str,
    env: Mapping[str, str],
    run: Run = sh,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], object] = time.sleep,
) -> int:
    """Wait for the PR's checks, LIMIT at most, then mark it ready through
    the hook's gate: 0 when it is, 1 when the gate refuses, with its reason
    printed, ASKED_EXIT when it refuses because someone asked for more, and
    2 when gh failed. A lead that wrote done pushed last
    minutes before, and checks still running would ask the owner for
    nothing.
    """
    number, repo = named(pr, env)
    if number is not None and repo:
        # The gate reads them again, and refuses what it cannot read.
        with contextlib.suppress(Unreadable):
            wait(number, repo, env, run, clock, sleep)
    reason = refusal(pr, env, run, fix="", sleep=sleep)
    if reason is not None:
        print(reason)
        return ASKED_EXIT if reason.startswith(ASKED_MORE) else 1
    done = run("gh", "pr", "ready", str(number), "-R", repo)
    if done.returncode:
        print(f"`gh pr ready` failed: {(done.stderr or done.stdout).strip()[:300]}")
        return 2
    return 0


def part_stop(env: Mapping[str, str]) -> float | None:
    """When the lead's part must stop, as seconds since the epoch, or None
    outside a job's part.
    """
    try:
        with open(os.path.join(env["RUNNER_TEMP"], STOP)) as file:
            return float(file.read())
    except (KeyError, OSError, ValueError):
        return None


def time_up(stop: float) -> str:
    """What the lead is told when the wait ended for the part's stop time."""
    said = time.strftime("%H:%M", time.gmtime(stop))
    return (
        f"Time is up: this part stops by {said} UTC. Do not wait or run this again. Set Progress to working with "
        "the exact next step, push nothing more, then ask for another part with claude-job-part continue if the "
        "job has time for one, or end."
    )


def checked(argv: list[str], env: Mapping[str, str], run: Run = sh, now: Callable[[], float] = time.time) -> int:
    """Wait for the named PR's checks, or with --now only read them, print
    the result, and ask for a rerun of what failed when the lead added
    --rerun and all have finished: a head is asked about once, and a run
    still going cannot be rerun.
    """
    rerunning, now_only = "--rerun" in argv, "--now" in argv
    number, repo = named(" ".join(word for word in argv if word not in ("--rerun", "--now")), env)
    if number is None or not repo or (rerunning and now_only):
        print("usage: claude-job-checks <number> [-R owner/name] [--rerun | --now]", file=sys.stderr)
        return 2
    stop = None if now_only else part_stop(env)
    left = LIMIT if stop is None else min(LIMIT, max(stop - now(), 0))
    try:
        checks = read(number, repo, env, run) if now_only else wait(number, repo, env, run, fail_fast=not rerunning, limit=left)
        code = result(number, repo, checks, run)
        if stop is not None and left < LIMIT and (running(checks) or left <= 0):
            print(time_up(stop))
            return code
        if rerunning and running(checks):
            print("Nothing is asked to be rerun while checks still run: run this again.")
            return 3
        if rerunning and failed(checks):
            ask_rerun(number, repo, checks, run)
    except Unreadable as error:
        print(f"The checks could not be read: {error}", file=sys.stderr)
        return 2
    return code


def main(argv: list[str], env: Mapping[str, str] = os.environ, stdin: TextIO = sys.stdin, run: Run = sh) -> int:
    """Answer as the hook or a step, or wait for the named PR's checks and print the result."""
    if argv == ["--hook"]:
        return hook(env, stdin, run)
    if len(argv) == WAITING_ARGUMENTS and argv[0] == "--ready":
        return ready(argv[1], env, run)
    if argv == ["--rerun-asked"]:
        return rerun_asked(None, env, run)
    if len(argv) == WAITING_ARGUMENTS and argv[0] == "--rerun-asked" and argv[1].isdigit():
        return rerun_asked(argv[1], env, run)
    if len(argv) == WAITING_ARGUMENTS and argv[0] == "--waiting" and argv[1].isdigit():
        return waiting(argv[1], env, run)
    return checked(argv, env, run)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
