# github_runner

Self-hosted GitHub Actions runners for Claude Code to work issues on. Every
job gets a fresh rootless container with a single-use registration, and the
container is removed when the job ends. The runner dials out to GitHub and
polls for jobs, so it needs no open port.

For plain CI of private repositories, with no Claude in the job, see
[`ci_runner`](ci_runner.md).

## What is where

```mermaid
flowchart LR
    G[GitHub]
    U[The user's devices]
    subgraph Host
        S[Sandbox units<br/>the host's own]
        subgraph Reg["ghregistrar"]
            K[The runner App's key]
            RS[Registrar script<br/>root-owned]
        end
        subgraph Coder["coder, rootless"]
            M[coder's systemd manager<br/>memory and swap limits]
            R1["github-runner-app-1<br/>one job, then a new container"]
            R2["github-runner-app-2"]
            P[podman socket<br/>the jobs' test services]
            T[Timers: rebuild, cleaner]
        end
        X[An executor instance<br/>the jobs' stacks]
    end
    K --> RS
    R1 -->|one sudo rule| RS
    R2 -->|one sudo rule| RS
    RS -->|a one-time registration| G
    R1 -->|polls, takes one job| G
    R2 -->|polls, takes one job| G
    M --> R1
    M --> R2
    R1 --> P
    R2 --> P
    R1 -->|stack up| X
    R2 -->|stack up| X
    U -->|the stacks' ports| X
    M -->|Requires| S
```

- **Two accounts, so a job cannot reach the key that registers runners.**
  The App's key is readable only by `ghregistrar`. `coder`, which runs the
  containers, reaches it through one sudo rule naming one root-owned
  script, and that script registers runners only for the listed
  repositories and slots.
- **One container per job, and the unit is the loop.** A runner takes one
  job and exits. The unit restarts, mints a new registration and starts a
  new container. Never restart the units by hand without checking: a
  restart kills the job in progress.
- **Slots, not repositories, are the unit.** Every repository has `runners`
  slots, and each slot has its own unit, registration, ports and rules.
- **The work runners are a cap on work in progress.** Past as many drafts
  the bot can still finish as the repository has work runners, working or
  stopped with rounds left, a newly labelled issue is labelled
  `<bot>:queued` and waits. Ready pull requests and those that wait for
  the owner hold nothing. When a job ends, or on the shared workflow's
  schedule, a stopped draft goes on, or the next queued issue starts:
  those with the entry's `priority_labels` first, then in the order they
  were queued. A comment on work that exists is never held, but the next
  part of an issue done in parts is new work, so it is held too. A working
  draft holds its place only while a job of it may run: a run under its title or
  its issue's queued or in progress, or it was set within half an hour. A job
  that ended frees its place at once.
- **A start that never ran is queued again.** When a job fails before it
  has a runner, as in a GitHub Actions incident, an issue the queue or a
  label started goes back in the queue at its old turn, the next time a job
  ends or the schedule runs. After three such starts in a row the bot
  comments with the runs' links and leaves the issue to you. A draft's
  continue that never ran counts as one of its rounds, but not as a job
  that moved nothing. A start that never went through the queue, such as a
  comment of the bot's for a flaky test, is posted again instead. A run you
  cancel while it waits for a runner looks
  the same to GitHub, so it is queued again too: to stop it, remove the
  issue's working label and `<bot>:queued`. This needs the work runners' cap, the App's
  `Actions: read`, and the caller workflow's own run names: with a
  `run-name` of its own, no lost start is recognised. An issue whose runner
  died before the job's first step is not recognised either.
- **One issue, one pull request.** An issue is one pull request in each
  repository it touches, however large: it goes on over jobs, and work
  that spans layers is built and reviewed one layer at a time. It is split
  into parts only when someone on the allow-list asks, in a comment or in
  the agreed plan. A repository whose entry says `split_issues: true` lets
  the lead split a large issue by itself instead, into up to four pull
  requests, each started by the merge of the one before.
- **A draft goes on while it moves.** A job that failed early goes on when
  it moved something, such as a commit or a check turned green, and waits
  for the owner when it moved nothing. Two continued jobs in a row with no
  new commit, no check turned green and no next step done hand it to the
  owner. One that moves goes on at most twelve times, and on the last the
  lead makes ready what stands on its own and proposes issues for the
  rest. A comment from the allow-list starts the count again.
- **The preview is the executor's.** A repository whose entry names an
  [`executor`](executor.md) instance has each slot registered as its
  caller, and a job brings the checkout up there with `stack up`.
- **The account is the boundary.** The jobs' test services run through
  `coder`'s podman socket, so a job can reach everything `coder` can. That
  is sound only while every repository served is the same owner's work,
  has no outside contributors, and what runs in a job is vouched for.
- **The team** the jobs call is [`claude_team`](claude_team.md)'s, mounted
  read only. A repository can opt into further skills and add its own
  instructions from the inventory.
- **The image is rebuilt every night, afresh every week,** so Debian's
  security updates reach it.

## A job

```mermaid
sequenceDiagram
    participant G as GitHub
    participant U as Runner unit (coder)
    participant R as Registrar (ghregistrar)
    participant C as Job container
    participant P as coder's podman
    participant X as The executor
    U->>R: sudo, the repository's name and the slot
    R->>G: sign with the App's key, ask for a one-time registration
    R-->>U: the registration
    U->>C: start a fresh container, registration in its environment
    C->>G: register, wait for a job
    G->>C: one job
    C->>C: check who asked, then run Claude Code and the team
    C->>P: start the test services
    C->>X: stack up: the slot's stack, the preview
    C->>G: push the branch, open or update the PR
    C-->>U: the container exits and is removed
    U->>U: empty the work folder, start again
```

The lead's wait for checks ends by the time its part of the job must stop,
however many still run.

A job that has ended replaces its own "Claude Code is working…" comment, if
one is left saying so, with the pull request's status and the run's link.

## What the lead decides

A pull request is not held for a question that has an answer. The lead
looks, in order, at the issue's acceptance lines, the spec and decision
documents, the mockup, and the repository's rules and existing code. What
it decides is built and listed under **Decisions** in the description, each
with its source; a comment overrides it.

**Not agreed** holds only what is left for the owner: contradicting or
silent sources where the choice changes the product, legal wording, a
hard-to-undo choice no source answers, and a choice about personal data,
permissions, money or an audit log that neither the issue's lines nor the
spec and decision documents say outright. Work outside the pull request and a bug that two
fixes did not settle become proposed issues, and matters of taste are
dropped. A reviewer's finding about the change's own code is fixed.

Read the **Decisions** and any ⚠️ summary line before merging.

## Ready pull requests

The lead marks a pull request ready only through a gate in the image: its
checks are green, it does not conflict with its base, and nobody on the
allow-list has asked for more since the job started. A level with the
tester also needs the tester's pass, which holds over an amend or a rebase
that leaves the pull request's own change outside `docs/` and Markdown as
it was. When a job ends before marking its draft ready and the gate
refuses it, the work goes on by itself with the gate's reason, within the
usual limits on rounds. A branch that is only behind its base
is ready as it is, so a green pull request may have been tested against a
slightly older base, and two changes that merge cleanly can still break
each other. The default branch's own CI is what catches that.

The lead does not wait for every check to start on a fix: it hears of the
first failure while the others still run, and takes in what failed
meanwhile before it pushes. Marking ready still needs every check finished
and green.

A failed, cancelled or timed out check that the lead believes is not its
change's is rerun once per head. A rerun that could rerun nothing does not
count.

## Previews

A job's preview is the slot's stack on an [`executor`](executor.md)
instance on the same host, which the repository's entry names. `stack up`
in the job sends the checkout's HEAD as a git bundle; the instance builds
it from the repository's `stack.toml` and starts it on the slot's ports of
its own range. The preview is for the job's roles, `tester`,
`tester-check` and `ux-designer`, which reach it from inside the job. The PR names no
address of it: that would tell GitHub the host's name and ports, and go
stale once the slot's next `stack up` replaces it. A person tries a pull
request from a workbench session instead, with its `try` skill
([`workbench`](workbench.md)). The stack stays up until the slot's next
`stack up`, or until nobody has used it for the instance's idle hours. A
repository with no executor has no preview.

The jobs keep coder's podman socket for the test services they start
themselves, on the slot's own ports, which only the job reaches.

## What the host must provide

The jobs are unreviewed code, and the role does not sandbox them. The role
refuses to run until `github_runner_sandbox_units` names the units of the
host's own hardening, and `coder`'s systemd manager then requires them, so
no job runs while one is down.

The host's sandbox must hold:

- **Who:** `github_runner_uid` and the whole subordinate range from
  `github_runner_subuid_start`. A service on the host's network runs as a
  subordinate ID, not as `coder`. Both are pinned, so the sandbox can name
  them before the account exists.
- **Must reach:** the internet, DNS, and the stack range of each executor
  instance its repositories name.
- **May answer from:** the slots' ports,
  `github_runner_preview_ports_start` to `github_runner_preview_ports_end`.
- **Must not reach:** anything else on the host, its LAN or its private
  network. The one exception is the GPU model server, where a repository
  opts into `gpu-models`. That reaches the jobs only: a stack's model is
  the executor instance's secret and its sandbox's port, not the job's
  environment, as the skill's "A stack's model" and the executor's
  "Secrets" say.

Test a sandbox with everything a job can do: plain `coder`, a job container,
a host-network service, and a port outside the range. All should be
refused, except the slot's own ports, the executor's stacks and the internet.

The role also needs:

- **A GitHub App that registers runners**, with Administration read and
  write on repositories and nothing else, installed only on the
  repositories served. Not the App Claude acts as, whose key a job can read.
- **A workflow in each repository served** that runs Claude Code on the
  runners' label. Its steps are scripts in the image, named
  `claude-job-*`.
- **A subordinate range of its own**, which no other account's overlaps.
- **The executor role first**, where a repository names an instance: the
  play registers the slots with it.

## Variables

Required, with no usable default:

| Variable                        | What it is                                                    |
| ------------------------------- | ------------------------------------------------------------- |
| `github_runner_sandbox_units`   | The host's units that sandbox `coder` and its range           |
| `github_runner_uid`             | `coder`'s uid, which the sandbox names                        |
| `github_runner_subuid_start`    | The start of `coder`'s subordinate ID range                   |
| `github_runner_app_id`          | The runner App's ID                                           |
| `github_runner_app_private_key` | The runner App's key, from the consumer's secret store        |
| `github_runner_repos`           | The repositories served. Empty installs and registers nothing |

An entry of `github_runner_repos`:

```yaml
github_runner_repos:
  - name: app
    repo: example/app
    port_base: 9100
    runners: 3            # optional
    instructions: |       # optional, Markdown for everyone in its jobs
      - How its preview wants starting.
    skills: [gpu-models]  # optional
    executor: stacks      # optional: the executor instance of its previews
    rebase_runner: true   # optional: one more slot, for rebases alone
    priority_labels: [urgent, bug]  # optional: queued issues with these first
    split_issues: true    # optional: let the lead split a large issue
```

The most used of the optional ones:

| Variable                                | Default        | What it is                                                                        |
| --------------------------------------- | -------------- | --------------------------------------------------------------------------------- |
| `github_runner_runners`                 | `3`            | Runners per repository, unless its entry says otherwise                           |
| `github_runner_bot`                     | `claude`       | The bot's name: what a comment mentions, and what the labels begin with           |
| `github_runner_labels`                  | the bot's name | What a workflow's `runs-on` names, besides `self-hosted`                          |
| `github_runner_memory_max`              | `3G`           | Memory of one job                                                                 |
| `github_runner_cpu_quota`               | `200%`         | CPU time of one job                                                               |
| `github_runner_job_env`                 | `{}`           | Environment of every job, never a secret, such as `PYTEST_XDIST_AUTO_NUM_WORKERS` |
| `github_runner_account_memory_max`      | `5G`           | Memory of everything `coder` runs, test services included                         |
| `github_runner_account_memory_swap_max` | `512M`         | Swap on top of that. Leave it bounded                                             |
| `github_runner_account_cpu_weight`      | none           | `coder`'s share of the CPU against the other accounts, 1 to 10000                 |
| `github_runner_preview_ports_start`     | `9100`         | The first port the jobs' test services may publish                                |
| `github_runner_preview_ports_end`       | `9199`         | The last                                                                          |
| `github_runner_strays_max_age_hours`    | `12`           | A container a job left outside any compose project goes after this long           |
| `github_runner_cache_max_gb`            | `5`            | A repository's dependency cache is emptied past this                              |
| `github_runner_version`                 | `latest`       | The Actions runner's version                                                      |
| `github_runner_image_packages`          | a few          | Debian packages baked into the image for the jobs                                 |
| `github_runner_start`                   | `true`         | `false` in a test container, which starts nothing                                 |

Every variable is described in
[`roles/github_runner/defaults/main.yml`](../roles/github_runner/defaults/main.yml).

## A minimal playbook

```yaml
- name: Claude's runners
  hosts: runners
  roles:
    - role: joonalai.hostkit.github_runner
      vars:
        github_runner_sandbox_units: [sandbox.service]
        github_runner_uid: 2001
        github_runner_subuid_start: 165536
        github_runner_app_id: "{{ vault_github_runner_app_id }}"
        github_runner_app_private_key: "{{ vault_github_runner_app_private_key }}"
        github_runner_repos:
          - name: app
            repo: example/app
            port_base: 9100
```

`sandbox.service` is the host's own and must be in place before this play.

## Running it

As `coder`, with `sudo -iu coder`:

```sh
systemctl --user list-units 'github-runner-*'
journalctl --user -u github-runner-app-1
```

A host that monitors the runners should count `Runner.Listener` processes
of `coder` and alert when fewer listen than the slots set up.
`Runner.Worker` counts the running jobs. A runner that cannot register
loops every ten seconds with the reason in its journal.
