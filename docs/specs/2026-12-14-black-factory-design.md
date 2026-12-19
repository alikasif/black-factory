# black-factory

- **Size:** Large
- **Status:** brief and architecture approved 2026-12-14; "Goose in its own container" approved 2026-12-15; program design in `docs/superpowers/plans/2026-12-14-black-factory.md`
- **Source idea:** https://theaiengineer.substack.com/p/what-is-a-software-factory

# Part 1: Product brief

## Problem
- Today each agent is started, each diff read and each PR merged by hand.
- `agent-foundry` has no required checks, so it is no safe base for unread merges.
- Agents must not be able to delete or corrupt the owner's other repos.

## Success
- A good ticket on the sample Rust app goes from label to merged with no human step.
- A change that fails any check, or that Karen has not cleared, cannot be merged by the factory or the owner.
- Merged work reaches production from the same pipeline, after Karen and the owner agree.
- Risky changes wait for the owner's click.
- Adding a second Rust app needs a new folder and a config file, no factory code change.
- The factory's GitHub token cannot change any other repo.

## Scope
- **In (v1):** one ticket at a time; coder, reviewer and Karen roles; formatting, lint, test, done-test and off-limits checks; one small sample Rust web app with API endpoints and no database; a log per run with cost; deployment to one target.
- **Out (v1):** parallel tickets, more deployment targets, databases, monitoring beyond a health check, other languages, other repos, agents writing their own tickets, a web UI.
- **Screens:** none. GitHub issues, PRs and a terminal command.

## Approaches considered
- **Picked by the owner: runner on the PC, merge gates in GitHub.** Easy to debug; PC must be on.
- **All in GitHub Actions.** No PC needed; needs a Claude credential in repo secrets, harder to debug.
- **Claude Code session driving subagents.** Dropped: a person starts every run, so it is not a factory.

## Decided by the owner
- Reusable factory, not built around one app.
- Uses the owner's GitHub identity.
- Standalone repo `black-factory`, holding the factory and the Rust apps. Exception to the "new repos go in `agent-foundry`" rule, so mistakes cannot touch other repos.
- Karen: a skeptical agent that verifies everything against spec, design and plan, and that no one can bypass (added 2026-12-14).
- The factory covers production deployment, not only merging (added 2026-12-14).
- First apps are web apps with API endpoints (added 2026-12-14).
- Agents run in Goose, with models from OpenRouter. No dependency on Claude or Anthropic (added 2026-12-14).
- Hosting on Google Cloud Run (added 2026-12-14).
- Goose runs in its own container (added 2026-12-15).
- Public repo (proposed in the brief, approved with it).

## Build order
1. **Ticket to merge**, including Karen. Shipping is unsafe until this works.
2. **Merge to production** for the sample app.
3. **Later:** databases, monitoring, production errors becoming tickets.

# Part 2: Architecture

## Components

| Component | Runs on | Job |
|---|---|---|
| Runner (Python, uv) | Owner's PC | Picks tickets, starts containers, pushes, opens PRs, turns on auto-merge |
| Agents (Goose) | Docker, own container; on the PC, and on GitHub for Karen | Talk to the model. Container holds the model key and nothing else: no files from the PC, no Docker access |
| Tool server | Next to the runner, outside Docker | Receives the agents' tool calls and carries them out inside the sandbox |
| Sandbox | Docker | Holds a copy of one app. All app code, cargo and tests run here. No keys |
| Checks workflow | GitHub Actions | Re-runs build, lint and tests on the PR |
| Karen workflow | GitHub Actions | Rules, Karen, then the owner's click if needed. Always runs from `main`, so a PR cannot change it |
| Deploy workflow | GitHub Actions | Takes merged code to staging, then production |
| Apps | `apps/<name>/` | Each Rust app with its `factory.toml` and `docs/` (spec, design, plan) |

No database. GitHub issues and labels hold ticket state; each run writes a local log folder.

## Main flow
1. Runner lists open issues labelled `ready-for-agent` and takes the oldest.
2. It turns the ticket down (comment, label `needs-info`) unless the owner wrote it and it names an app, a plan item and a done test.
3. It creates branch `ticket/<issue>` and commits the done test as the first commit.
4. The sandbox runs the done test. It must compile and **fail**. If it passes or does not compile, the ticket is turned down.
5. **Coder** gets a copy of the app folder and the ticket, and works until the done test and all app tests pass.
6. **Reviewer** reads the diff and returns findings. The coder fixes them. At most 2 rounds.
7. Runner repeats the cargo checks in a fresh sandbox, pushes the branch, opens a PR labelled `factory` and turns on auto-merge.
8. GitHub runs the checks workflow and the **Karen** workflow.
9. Karen says no: her report goes back to the coder for one more attempt, from step 5. A second no ends the run.
10. Karen says go: risky changes wait for the owner's click, everything else merges by itself. Merging closes the issue.
11. Second no, out of turns or out of rounds: auto-merge off, issue gets `ready-for-human`, and the runner moves on. Putting `ready-for-agent` back starts a fresh attempt.
12. After a go, the runner waits until the PR is merged or closed before taking the next ticket.
13. If `main` moves during that wait, the runner merges it into the branch. Every check, Karen and any owner click start again for the new commit.
14. The merge starts the deployment flow.

## Ticket format
A GitHub issue form with four fields:
- **App:** folder name under `apps/`.
- **What and why:** plain text.
- **Plan item:** the plan slice it delivers, or for a bug, the spec line the app breaks.
- **Done test:** full Rust source, saved as `apps/<app>/tests/done_<issue>.rs`. It starts the built server on a free local port and calls it over HTTP, so it compiles before the endpoint exists and fails with a wrong answer instead.

Only issues written by the owner count, and issue comments are never passed to agents. The repo is public, so anyone can open an issue or comment.

## `apps/<name>/factory.toml`
```toml
max_turns = 80             # steps one agent run may take
risky_paths = ["src/auth/**"]   # extra paths that wait for the owner
```
- The Rust version is pinned per app in `rust-toolchain.toml`, used by the containers and by GitHub. Otherwise a new Rust release could add lint warnings and fail every ticket.
- v1 handles web apps: one Rust server that answers API calls and can also serve web pages. It must take its port from the `PORT` setting and answer `GET /health`.
- Each app keeps a description of its endpoints in `openapi.json`. Adding an endpoint is normal ticket work; changing or removing an existing one waits for the owner, because callers may depend on it.
- Defaults that apply to every app and cannot be switched off here: `build.rs`, `Cargo.toml`, `Cargo.lock`, `rust-toolchain.toml`, `migrations/`, added `unsafe`, and edits to existing test files, and changed or removed endpoints.

## Karen
Karen gives the final go-ahead on every PR to `main`, including the owner's own.

**What she checks against**
- The app's approved `docs/spec.md`, `docs/design.md` and `docs/plan.md`, read from `main`, plus the ticket. For factory changes, the factory's own three documents.
- Tickets cannot edit these documents. Approved copies go into `black-factory` before the first ticket; `agent-home` stays the place where they are written.

**How she works**
- Trusts nothing she is told. She does not get the coder's or reviewer's messages, only the documents, the ticket and the code.
- Lists every requirement the plan item covers, then proves each one by running something or pointing at exact code.
- "Tests pass" is not proof by itself. She checks that the tests really test the requirement, and tries cases they miss.
- Looks for what is missing, what differs from the design, and what was built without being asked for.
- If the documents contradict each other, the answer is no until the owner fixes them.

**What she returns**
```
{items: [{source: "spec" | "design" | "plan" | "ticket", requirement: string,
          status: "proven" | "not_proven" | "contradicted", evidence: string}],
 unrequested: string[]}
```
A script makes the decision, not Karen's wording: go only if there is at least one item, every item is `proven` with evidence, and `unrequested` is empty. A crash, timeout or malformed answer gets one more try; a second one is a no. A real no is never retried (approved 2026-12-15). The report is posted on the PR.

**Why she cannot be bypassed**
- Her result is the workflow's own result, accepted only from GitHub Actions. Nobody can post it by hand.
- Her workflow, prompt and script always come from `main`, so a PR that edits Karen is judged by the current Karen.
- The owner's click comes after her go and cannot replace it. There is no override label or command.
- Disagreeing with Karen means changing the code, the ticket or the documents.
- **The one limit:** GitHub always lets a repo owner switch the rules off in settings. Deployment therefore checks Karen's go again, which stops a change merged that way. An owner who also rewrites the deploy workflow could still get past it; no setup on a personal account prevents that.

**Keeping her safe to run**
- PR code never runs next to her model key. Goose runs in its own container, separate from the sandbox, with one working tool, which runs a command inside the sandbox. Her sandbox has no network while she works.
- Goose's container holds no PR files, so instruction files inside the PR are not loaded.
- She runs only for branches in this repo, never for forks.

## Merge checks

| Workflow | Job | Fails when |
|---|---|---|
| Checks | `rust` | formatting, clippy (warnings denied) or tests fail in any app |
| Checks | `factory-tests` | the runner's own Python tests fail |
| Checks | `checks` (required) | a job above did not succeed |
| Karen | `rules` | a `ticket/*` branch touches anything outside its app, edits that app's `factory.toml` or `docs/`, or changes the done test from the issue's text |
| Karen | `karen` | Karen's answer is not a go |
| Karen | `human-review` | the owner rejects; starts only for risky changes and any branch not named `ticket/*` |
| Karen | `go-ahead` (required) | a job above failed, was cancelled, or was skipped when it was needed |

- `checks` and `go-ahead` always run. GitHub counts a skipped job as passed, so they must check each result themselves.
- The Karen workflow uses the `pull_request_target` trigger, which takes the workflow from `main`. GitHub warns against running PR code there; hence the container wrapper above.
- `human-review` uses a GitHub environment with the owner as required reviewer. "Prevent self-review" stays off, because the PRs are opened under the owner's identity.

**Off limits versus risky:** a ticket can never change the factory, the workflows, `factory.toml` or the app's documents. The owner changes those on a normal branch, which needs Karen and the owner's click.

## Deployment to production
1. A merge to `main` builds the changed app once. That exact build is used in every later step.
2. The workflow confirms `go-ahead` passed for the merged PR. If not, it stops.
3. The build goes to **staging**, and the app's smoke tests run against it.
4. **Karen** checks the staged build against the spec, with the same rules as before.
5. The **owner clicks** to approve production. If several builds are waiting, the newest is the one to approve.
6. The build goes to **production** and a health check runs.
7. If the health check fails, the previous version is put back and an issue is opened.

- Production always needs the owner's click in v1: outsiders see it at once, and not everything can be undone.
- Production credentials live only in GitHub's `production` environment. The runner, the coder and the reviewer never hold them, and neither does Karen.
- Each target is its own folder under `deploy/`, so adding one changes no factory code. `factory.toml` names the app's target.

**First target: Google Cloud Run**
- Runs a container and gives it a web address. No server to look after, and it can scale to zero when unused.
- Two services per app, `<app>-staging` and `<app>`, both given the exact same container image.
- Going back: Cloud Run keeps earlier versions, so traffic is switched back to the last good one.
- Files written inside a Cloud Run container are lost when it stops. An app that stores data needs a real database, which is why databases are a later step.
- Uses a Google Cloud project of its own, separate from any existing project, with a budget alert.
- GitHub logs in to Google without a stored key, limited to this repo.
- App secrets are kept in the host, one set for staging and one for production.

## Repo rules
- `main`: PR required, `checks` and `go-ahead` required and accepted only from GitHub Actions, branch up to date before merge, no bypass for admins, no force-push or deletion.
- Auto-merge allowed; merged branches deleted.
- Actions policy: only the `pull_request_target` trigger may start a workflow (added 2026-12-16). GitHub then takes every workflow from `main`. Without it, a PR could bring its own job named `go-ahead`, and GitHub accepted that as the real one.

## Protecting other repos and the merge checks

| Factory token permission | Level | Why |
|---|---|---|
| Contents, Pull requests, Issues | write | push, open and merge PRs, label tickets |
| Actions | read | see check results |
| Workflows | none | cannot edit the merge checks |
| Deployments | none | cannot click "approve" for the owner |
| Administration | none | cannot change repo rules or the reviewer |

- Fine-grained token, `black-factory` only, with an expiry date.
- Runner uses only this token. It turns off the PC's saved git login for its own git calls; otherwise git could silently push with the owner's full access.
- Runner keeps its own clone, separate from the owner's working copy.
- Agents get a copy of one app folder, without `.git`. The runner copies back regular files only. A shared `.git` would let an agent plant a hook that runs on the PC.
- The runner never runs cargo or app code directly on the PC.

## Roles and models

| Role | Model | Can change code |
|---|---|---|
| Coder | a cheaper coding model | yes |
| Reviewer | the model that does best in the trial | no, its copy is thrown away |
| Karen | the model that does best in the trial, from a different company than the coder's | no, her copy is thrown away |

The exact models are picked by a trial on planted mistakes. Each run has a limit on steps and time. Reviewer and Karen answers must match a JSON schema; anything else counts as a rejection.

```
Reviewer -> {findings: [{file: string, line: int, problem: string, fix: string}]}   empty list = done
rules    -> {violations: string[], risks: string[]}   violations fail the PR; risks start human-review
```

## Goose in its own container
```
Goose container --HTTP + one-time password--> tool server --docker exec--> sandbox
 model key only                                outside Docker               app copy, no keys
```
- **Why:** the first design ran Goose directly on the PC. Testing showed Goose always adds a `load_skill` tool, which read skills from the owner's `~/.claude/skills`.
- **No shared folders and no Docker access.** Access to Docker would mean full control of the PC.
- **`load_skill` is still there.** It cannot be removed by settings. In the container it finds only the two skills built into Goose.
- **The password** is new for every run and is never put in the sandbox. The coder's sandbox has network access, so without it, app code could call the tool server.
- **The tool server** listens only where containers on the same machine can reach it, never on the home network.
- **Same limits as the sandbox:** non-root, no extra privileges, capped memory, CPU and processes.

## Model provider
Agents run in Goose, an open-source agent tool that works with many model providers. Keys and models are settings, never code.

```
# .env on the PC, outside git
OPENROUTER_API_KEY=<key>
CODER_MODEL=<model id>
REVIEWER_MODEL=<model id>
GITHUB_FACTORY_TOKEN=<token>
```
- Karen runs on GitHub, so she cannot read `.env`. Her key is a GitHub secret and her model is a repository variable. The factory token cannot change either.
- Two OpenRouter keys, one for the PC and one for Karen, each with its own credit limit. That limit is the spending cap.
- All Goose-specific code sits in one module, so another agent tool can replace it.

## Commands
```
black-factory run --once      handle one ticket, then stop
black-factory run             keep polling
black-factory doctor          check Docker, tokens and repo rules
```

## Accepted risks
- The Goose container has internet access, because it must reach the model. It also holds the model key. The agent has no tool that can run a command or read a file there; a test checks this again on every Goose upgrade.
- The sandbox has internet access while the coder works, so a malicious crate could reach the internet or the home network. It finds no keys there. New dependencies wait for the owner before merge.
- Spending is capped per key, not per ticket. Steps and time are capped per run.
- Agent PRs appear under the owner's name; the `factory` label marks them.
- The owner can switch off repo rules in settings; see Karen's one limit.
- Karen is an AI and can be wrong. She adds to the build, lint and test checks and never replaces them.
- A second model key is stored in GitHub as a secret, because Karen runs there.
- Karen runs at least twice per change that ships, plus once per update from `main`. That adds cost and time.

## Open decisions
- None.
- Decided 2026-12-15: coder `deepseek/deepseek-v4.1-flash-1017`, reviewer and Karen `qwen/qwen4-35b-a3b`.

## How each success line is met

| Success line | Met by |
|---|---|
| Good ticket merges by itself | Flow steps 1 to 10 |
| Failing or uncleared change cannot merge | `checks` and `go-ahead` required, no admin bypass |
| Reaches production | Deployment steps 1 to 7 |
| Risky changes wait | `human-review` |
| Second app needs no code change | `apps/<name>/factory.toml` |
| Other repos safe | One-repo token, saved login off, no `.git` in containers |

## Facts checked 2026-12-14
- GitHub docs: permissions per endpoint for fine-grained tokens, skipped-job behaviour, expected source of a required check, environment reviewers on public repos, auto-merge, and that `pull_request_target` runs from the default branch and satisfies required checks.
- Goose docs and v1.63.0 source: unattended runs, a recipe's tool list replacing the default tools, enforced answer format, Windows and Linux builds.
- Cloud Run deploy action docs: login from GitHub without a stored key.
- Google docs: Cloud Run versions, switching traffic back, monthly free allowance, files not kept.
- Tested 2026-12-15 on Windows: Goose v1.63.0 with OpenRouter in its own container, calling the tool server on the PC. Not tested yet on Linux, where Karen runs.
- Not tested yet: the whole chain on a real repo. Slice 1 should prove the merge checks before any agent runs, including that a PR cannot fake or replace Karen's result.
