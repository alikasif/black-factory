# black-factory: program design, build step 1 (ticket to merge)

- **Size:** Large
- **Status:** program design and slices approved 2026-12-15. Goose in its own container approved 2026-12-15. Slices 1, 2a and 2b merged (PR #1); slice 3 merged (PR #2); slice 4a merged (PR #3); slice 4b merged (PR #4); slice 5 merged (PRs #5 and #10); slice 6a merged (PR #12); slice 7 merged (PR #21); slice 8 merged (PR #22); slice 9 merged (PR #28)
- **Spec:** `docs/superpowers/specs/2026-12-14-black-factory-design.md`
- **Covers:** ticket to merge, including Karen. Deployment gets its own program design once this works
- **Slices:** at the end of this file

## Choices made here
- **Python 3.13, uv**, like the owner's other tools. Rust is for the apps.
- **GitHub access through the `gh` command**, given the factory token through `GH_TOKEN`. Already on the PC and on GitHub's machines, so no extra library.
- **Goose runs in its own container**, apart from the sandbox, with no folders from the PC. See "Why Goose moved into a container" below.
- **Goose is pinned** to v1.63.0 in `image/goose/Dockerfile`, which verifies its checksum. `--no-profile` is not used: in this version it also drops the recipe's own tools.
- **Tool server:** the official `mcp` Python library over HTTP, run inside the runner's own process and served by `uvicorn`, which `mcp` already installs.
- **Where the tool server listens:** `127.0.0.1` on the PC. On Linux, Docker's own bridge address, because containers there cannot reach `127.0.0.1`. Never `0.0.0.0`.
- **The recipe is sent to Goose as JSON through standard input**, with all inputs already filled in. This avoids the Windows limit on command length and keeps inputs off the command line.
- **Every `{` before `{`, `%` or `#` is sent as `\u007b`.** Goose reads `{{` as its own template syntax and rejected ordinary Rust code such as `format!("{{}}")`. Goose's `--params` are not used for the same reason.
- **New dependencies:** `pyyaml` reads the recipe files before they are sent; `python-dotenv` reads `.env`.
- **Sandbox settings** follow the owner's `sih` harness (`agent-foundry/self-improving-harness/src/harness/sandbox/container.py`): non-root user, no extra privileges, limits on memory, CPU and processes, and Windows process handling.
- **Build output** stays in a Docker volume, not in the shared Windows folder, which would be slow.
- **Same agent code on the PC and on GitHub.** Only the key and model differ.
- **Rust web framework:** Axum for the sample app; versions looked up when it is built.

## Directory tree
```
black-factory/
  pyproject.toml  uv.lock  .env.example  .gitattributes  README.md
  .github/
    ISSUE_TEMPLATE/ticket.yml
    workflows/        checks.yml  karen.yml
  image/
    sandbox/Dockerfile   Rust sandbox
    goose/Dockerfile     pinned Goose, nothing else
  docs/               spec.md  design.md  plan.md  (the factory's own, read by Karen)
  apps/notes-api/     sample app: factory.toml, rust-toolchain.toml, openapi.json, docs/, src/, tests/
  src/black_factory/
    cli.py            entry point, no logic
    settings/         runner.py (.env)  app.py (factory.toml)
    tickets/          ticket.py
    github/           gh.py  issues.py  pulls.py  runs.py
    repo/             clone.py  workspace.py
    sandbox/          container.py  cargo.py  tool_server.py
    agents/           goose.py  coder.py  reviewer.py  karen.py  recipes/*.yaml
    rules/            change.py  limits.py  risks.py  endpoints.py
    gate/             rules_job.py  karen_job.py  go_ahead.py
    runner/           work.py  follow.py  loop.py  doctor.py
  tests/              mirrors src/black_factory/
```

**Who may import whom** (no cycles)
```
settings, tickets, repo, sandbox   import no other factory package
github                             -> tickets
rules                              -> settings, tickets
agents                             -> settings, tickets, sandbox
gate                               -> all of the above
runner                             -> all of the above except rules and gate
cli                       -> everything
```

## Call tree
All calls are new.
```
black-factory run [--once]
└─ loop.run_forever
   ├─ loop.recover_interrupted            tickets left half done by a crash
   ├─ issues.next_ready
   ├─ ticket.parse_ticket                 -> Ticket, or TicketProblem -> needs-info
   └─ work.work_ticket
      ├─ clone.start_branch               ticket/<issue>, from fresh main
      ├─ workspace.copy_app_out           app folder only, no .git
      ├─ cargo.run_done_test              must compile and fail
      ├─ clone.commit_done_test
      ├─ work.build_change
      │  ├─ coder.write_change            -> goose.run_agent
      │  │     ├─ tool_server.serve_tools    stops when the run ends
      │  │     └─ docker run goose           calls the tools, which act in the sandbox
      │  ├─ reviewer.review_change        at most 2 rounds with the coder
      │  ├─ workspace.copy_app_back       regular files only
      │  └─ cargo.run_checks              fresh sandbox
      ├─ clone.push_branch
      ├─ pulls.open_or_update             label factory, "Closes #n", auto-merge on
      ├─ runs.wait_for_karen              -> KarenResult
      └─ work.follow_until_closed         keeps the branch up to date with main

black-factory gate rules --pr N           GitHub, karen.yml, job `rules`
└─ rules_job.check_rules
   ├─ change.read_change
   ├─ limits.find_violations
   └─ risks.find_risks -> endpoints.broken_endpoints

black-factory gate karen --pr N           GitHub, karen.yml, job `karen`
└─ karen_job.judge_pr
   ├─ workspace.export_commit             PR code as plain files
   ├─ cargo.fetch_dependencies            then the network is cut
   ├─ karen.inspect                       -> KarenReport
   ├─ karen.decide                        -> go or no
   └─ pulls.post_report

black-factory gate go-ahead               GitHub, karen.yml, job `go-ahead`
└─ go_ahead.allowed

black-factory doctor
└─ doctor.run_checks
```

## Files
All NEW.

| File | Reason |
|---|---|
| `settings/runner.py`, `settings/app.py` | Read and check `.env` and `factory.toml` |
| `tickets/ticket.py` | What a ticket is, and how to read one from an issue |
| `github/gh.py` | The only place that starts `gh` |
| `github/issues.py`, `pulls.py`, `runs.py` | Tickets and labels; PRs and reports; workflow results |
| `repo/clone.py` | The runner's own git clone, with the PC's saved login switched off |
| `repo/workspace.py` | Copies app files out of and back into the clone |
| `.gitattributes` | Same line endings on Windows, in Docker and on GitHub |
| `image/sandbox/Dockerfile` | Rust sandbox image (moved from `image/Dockerfile`) |
| `image/goose/Dockerfile` | Goose image: pinned version, checksum verified, non-root |
| `apps/notes-api/` | Sample app. Ships with an HTTP test client and a helper that starts the server, so a done test compiles without new dependencies |
| `sandbox/container.py` | Starts, uses and removes one Docker container |
| `sandbox/cargo.py` | Format, lint, test and done-test commands |
| `sandbox/tool_server.py` | The tools Goose offers the model; every one acts inside the sandbox. Serves them over HTTP, password required |
| `agents/goose.py` | The only file that knows about Goose |
| `agents/coder.py`, `reviewer.py`, `karen.py` | Build each role's input, read its answer |
| `agents/recipes/*.yaml` | Each role's instructions, tools and answer format |
| `rules/change.py` | What a PR changed, as plain data |
| `rules/limits.py`, `risks.py`, `endpoints.py` | Off-limits files; what needs the owner; removed or changed endpoints |
| `gate/rules_job.py`, `karen_job.py`, `go_ahead.py` | One file per job in `karen.yml` |
| `runner/work.py`, `loop.py`, `doctor.py` | Do one ticket; keep going; check the setup |
| `.github/workflows/checks.yml` | Format, lint, tests for apps and factory; required check `checks` |
| `.github/workflows/karen.yml` | `rules`, `karen`, `human-review`, `go-ahead`; always from `main` |

Each Python module gets a matching test file. `cli.py` is covered by running the commands.

## Types and signatures
```python
# settings
@dataclass(frozen=True)
class RunnerSettings:
    repo: str; github_token: str; openrouter_key: str
    coder_model: str; reviewer_model: str

@dataclass(frozen=True)
class AppSettings:
    max_turns: int; risky_paths: tuple[str, ...]

def load_runner_settings(env_file: Path) -> RunnerSettings: ...
def load_app_settings(app_dir: Path) -> AppSettings: ...

# github
class GhError(Exception): ...
def gh(*args: str, token: str) -> str: ...
def next_ready(repo: str, owner: str, token: str) -> Issue | None: ...
def open_or_update(repo: str, branch: str, ticket_number: int, token: str) -> int: ...
def wait_for_karen(repo: str, commit: str, token: str) -> KarenResult: ...
@dataclass(frozen=True)
class KarenResult:
    go: bool; report: str

# repo
class Clone:
    def start_branch(self, name: str) -> None: ...
    def commit(self, message: str) -> str: ...            # returns the commit id
    def push_branch(self, name: str) -> None: ...
    def merge_main(self) -> bool: ...                     # False on conflict
def copy_app_out(clone: Path, app: str, to: Path) -> None: ...
def copy_app_back(work: Path, clone: Path, app: str) -> None: ...   # refuses links

# sandbox
@dataclass(frozen=True)
class CommandResult:
    exit_code: int; output: str
class Sandbox:                                            # context manager
    def __init__(self, work: Path, network: bool) -> None: ...
    def run(self, command: str, timeout_s: int) -> CommandResult: ...
    def cut_network(self) -> None: ...
def build_image(tag: str, image_dir: Path) -> None: ...   # two images now
class DoneTest(Enum):
    FAILS = "fails"; PASSES = "passes"; DOES_NOT_COMPILE = "does_not_compile"
def run_done_test(sandbox: Sandbox, number: int) -> DoneTest: ...
def run_checks(sandbox: Sandbox) -> CommandResult: ...

# sandbox/tool_server.py: coder gets all three; reviewer and Karen only `run`
def run(command: str) -> str: ...
def write_file(path: str, content: str) -> str: ...
def replace_text(path: str, old: str, new: str) -> str: ...
@dataclass(frozen=True)
class ToolAddress:
    url: str; password: str                               # url as seen from a container
@contextmanager
def serve_tools(container: str, tool_names: Sequence[str]) -> Iterator[ToolAddress]: ...

# agents
@dataclass(frozen=True)
class AgentRun:
    recipe: Path; tools: tuple[str, ...]; inputs: dict[str, str]
    model: str; max_turns: int; timeout_s: int
class AgentFailed(Exception): ...                         # crash, timeout, bad answer
def run_agent(run: AgentRun, sandbox: Sandbox, key: str) -> dict[str, object]: ...
def write_change(ticket: Ticket, feedback: str | None, ...) -> None: ...
def review_change(ticket: Ticket, diff: str, ...) -> list[Finding]: ...
def inspect(brief: KarenBrief, ...) -> KarenReport: ...
def decide(report: KarenReport) -> bool: ...

@dataclass(frozen=True)
class KarenItem:
    source: Literal["spec", "design", "plan", "ticket"]
    requirement: str
    status: Literal["proven", "not_proven", "contradicted"]
    evidence: str
@dataclass(frozen=True)
class KarenReport:
    items: tuple[KarenItem, ...]; unrequested: tuple[str, ...]

# rules: plain functions on plain data, no network
@dataclass(frozen=True)
class Change:
    branch: str; files: tuple[ChangedFile, ...]
def find_violations(change: Change, ticket: Ticket | None) -> list[str]: ...
def find_risks(change: Change, app: AppSettings) -> list[str]: ...
def broken_endpoints(before: dict, after: dict) -> list[str]: ...

# gate
def allowed(rules: str, karen: str, human: str, human_needed: bool) -> bool: ...

# tickets
@dataclass(frozen=True)
class Issue:
    number: int; author: str; body: str
@dataclass(frozen=True)
class Ticket:
    number: int; app: str; goal: str; plan_item: str; done_test: str
class TicketProblem(Exception): ...
def parse_ticket(issue: Issue, owner: str) -> Ticket: ...   # only the owner's issues count

# runner
class Outcome(Enum):
    MERGED = "merged"; TURNED_DOWN = "turned_down"; NEEDS_HUMAN = "needs_human"
def work_ticket(ticket: Ticket, ...) -> Outcome: ...
```
`...` in a parameter list stands for the clone, sandbox and settings objects passed in by the caller.

## Pseudocode

**One agent run**
```
run_agent(run, sandbox, key):
  recipe = recipe file + inputs + tool server address and password, as escaped JSON
  with serve_tools(sandbox, run.tools):
    docker run goose image, recipe on standard input, key passed by name only
    out of time -> remove the container, AgentFailed
  return the JSON in the last message; none or malformed -> AgentFailed
```

**One ticket**
```
work_ticket(ticket):
  label issue factory-working
  start branch; copy app out; add done test
  if done test PASSES or DOES_NOT_COMPILE: comment why, label needs-info, stop
  commit done test
  feedback = none
  twice:
    build_change(ticket, feedback)          AgentFailed -> label ready-for-human, stop
    push; open or update PR; auto-merge on
    result = wait_for_karen(commit)
    if go: return follow_until_closed()
    feedback = Karen's report
  auto-merge off; label ready-for-human
```

**Coder and reviewer**
```
build_change(ticket, feedback):
  coder writes
  up to 2 rounds: findings = reviewer; if none, stop; coder fixes
  put the approved done test back, whatever the coder did to it
  copy app back; run all checks in a fresh sandbox
  if checks fail: coder gets the output once; a second failure raises AgentFailed
```

**While a PR waits for the owner**
```
follow_until_closed:
  every minute:
    PR merged -> MERGED;  PR closed -> label ready-for-human, NEEDS_HUMAN
    main moved -> merge main into the branch
                  conflict, failed checks or Karen says no -> NEEDS_HUMAN
```

**Karen's job**
```
judge_pr(pr):
  documents = spec, design, plan from main
  ticket    = the issue for ticket/*; otherwise the PR description
  export PR code; fetch dependencies; cut the network
  report = karen.inspect(...)       AgentFailed -> once more; again -> post the reason, exit 1
                                    a real no is never retried
  post report; exit 0 if decide(report) else 1

decide(report):
  at least one item, all proven, all with evidence, nothing unrequested
```

**Final check**
```
allowed(rules, karen, human, human_needed):
  rules == success and karen == success
  and (human == success, or human == skipped and not human_needed)
```

## Details the spec left open
- **What counts as "unrequested":** behaviour, endpoints, settings or dependencies nobody asked for. Tests and small helpers that serve the ticket are fine. Without this, Karen could reject every PR.
- **Links made in the sandbox** look like plain files to Python on Windows. `copy_app_back` finds them by the tag Windows puts on them, and refuses them, pipes and `.git` folders.
- **Old builds:** Cargo rebuilds only files newer than its last build. `copy_app_out` dates every copy now; otherwise code from an abandoned attempt could make a done test pass.
- **Shared build folder:** the coder's sandbox and the fresh one share `/target`, so a coder could tamper with the build the runner then checks. GitHub builds again from nothing, so this cannot get a change merged.
- **The coder may not edit existing files under `tests/`**, helpers included, because such an edit makes the PR wait for the owner.
- **Deleting work folders (slice 7):** Windows cannot delete links made in the sandbox. Delete the contents from inside a container first.
- **Line endings:** issue text arrives with Windows line endings. `parse_ticket` normalizes them, and the done-test comparison uses the normalized text on both sides.
- **`karen.yml` hardening:** runs on opened, updated, reopened and edited PRs; least permissions per job; outside actions pinned to exact commits; no shared cache.
- **PRs that change the approved documents** may change nothing else. Otherwise someone could rewrite the spec to fit the code in one PR. For these, Karen checks that the documents agree with each other, and the owner clicks.
- **The owner's own PRs** name their plan item in the PR description. Editing the description runs Karen again.
- **Forks:** Karen's job fails at once, before any secret is used.
- **Crash recovery:** at start, an issue labelled `factory-working` with an open PR is followed to the end; one without a PR gets `ready-for-human`.
- **Bootstrapping:** the first PRs, up to the one that adds Karen, merge before she can guard anything. The repo rules go on straight after that.
- **Run log:** `runs/<issue>-<time>/` holds each agent's input, answer and cost. Cost is the key's usage before and after, read from OpenRouter.

## How it is tested
- **Rules, decisions, ticket reading:** plain unit tests. This is where a mistake lets bad code merge, so every "no" case gets a test.
- **Sandbox and cargo:** tests against real Docker, with a tiny Rust project.
- **Agents:** a fake Goose program for failures, timeouts and bad answers; a few real, paid runs kept separate.
- **GitHub rules:** real PRs on the new repo, including attempts to cheat: fake check name, edited Karen, edited done test, fork PR.

## Must be proven before building on it
1. **Tools are locked down.** On Windows and Linux, each recipe lists every tool it has and tries to read the machine's environment variables. No key and no file from the PC may be readable. The tool list must be exactly ours, plus Goose's `final_output` and `load_skill`.
   - **Loosened with the owner's OK (2026-12-15):** the first version said "only our tools may appear". `load_skill` cannot be switched off, only blocked or made harmless.
   - The test runs again on every Goose upgrade.
2. **Answers are usable.** Goose's output reliably contains the answer in the required format.
3. **Merges are blocked.** Karen's workflow stops a merge, and an edited copy of it in a PR has no effect.
4. **Karen judges well.** The chosen model rejects PRs with planted mistakes and also approves correct ones. Both rates are measured, because a Karen who always says no is as useless as one who always says yes.

- 1 failed on 2026-12-15 with Goose running directly on the PC; see the next section.
- If 2 fails, only `agents/goose.py` and the recipes change.
- If 4 fails, try another model before changing any code.

## Why Goose moved into a container
Tested 2026-12-15 on Windows with Goose v1.63.0 and `deepseek/deepseek-v4.1-flash-1017`.

| Test | Goose on the PC | Goose in a container |
|---|---|---|
| Model key visible in the sandbox | no | no |
| `load_skill` reads the owner's skills | **yes** | no: "not found" for a skill that exists on the PC |
| Agent can use our tools | yes | yes |
| Tool server call without the password | not applicable | refused (401) |
| 150 KB of input | not tested | works |
| Rust code with `{{ }}` in the input | not tested; same template rules apply | fails as is, works when escaped |

- Goose's own "never allow" setting did not block `load_skill`. A hook did, but the owner chose the container as more future proof.
- Answer format: correct on 5 runs out of 5 (slice 2b, 2026-12-15).
- Linux: works on GitHub's machines (slice 5, 2026-12-15).

# Slices

Each slice works end to end and is checked before the next starts. The riskiest unknowns come first: the four proofs are slices 2b, 4a, 5 and 6. Line counts are estimates of code and tests together. A slice that grows past about 200 lines is split before it is built.

After slices 1 to 3: stop and show the diff.

## Slice 1: sandbox runs a done test (~180 lines)
- **Builds:** local repo `D:\GitHub\black-factory` (git only, not on GitHub yet), `pyproject.toml`, `.gitattributes`, `image/Dockerfile`, `sandbox/container.py`, `sandbox/cargo.py`, sample app `apps/notes-api` with only `GET /health` and its test helpers.
- **Verify:** `uv run pytest tests/sandbox -m docker`. Done-test fixtures report `FAILS`, `PASSES` and `DOES_NOT_COMPILE` correctly, and a second run reuses the build volume.
- **Needs from you:** nothing.

## Slice 2a: tool server over HTTP (~200 lines, about half already written)
- **Builds:** `sandbox/tool_server.py` with `serve_tools`, `image/goose/Dockerfile`; moves the sandbox image to `image/sandbox/`.
- **Verify:** `uv run pytest tests/sandbox -m docker`. From inside the Goose container, a call with the password works and one without it is refused. The server stops when the block ends.
- **Needs from you:** nothing.

## Slice 2b: Goose is locked down (proofs 1 and 2, ~170 lines)
- **Builds:** `agents/goose.py`, `settings/runner.py` (only the OpenRouter key; each later slice adds the settings it uses), a probe recipe in `tests/agents/`, and a fake model server so most tests are free.
- **Verify:** `uv run pytest tests/agents -m live` on Windows. The probe agent must:
  - have exactly `run`, `write_file`, `replace_text`, `final_output` and `load_skill`, checked against what Goose sends the model where possible, not only the model's own list
  - find no key and no skill from the PC
  - receive `{{ }}`, `{% %}` and `{# #}` unchanged
  - return JSON in the required shape on 5 runs out of 5
- Failures, timeouts and bad answers are tested without a model.
- **Needs from you:** nothing; the OpenRouter key is in `.env`.

## Slice 3: coder makes a done test pass (~160 lines)
- **Builds:** `tickets/ticket.py` (reading only), `agents/coder.py`, coder recipe, `repo/workspace.py`.
- **Verify:** live test with a written-out ticket, "add `GET /notes` returning `[]`". The done test goes from `FAILS` to `PASSES`, all app checks pass, the done test file is unchanged, and only `apps/notes-api` files changed.
- **Needs from you:** a first coder model, or my suggestion.

**Stop here and show the diff.**

## Slice 4a: Karen judges locally (proof 4)
- **Builds:** `agents/karen.py` with `decide`, her recipe, `docs/` for `notes-api`, and a trial set in `tests/trial/`: 4 correct changes and 4 with planted mistakes (missing requirement, weakened test, unrequested endpoint, wrong status code).
- **Verify:**
  - `decide` unit tests, every "no" case included
  - all 8 changes pass format, lint, the done test and their own tests, so only Karen can tell them apart
  - `uv run python tests/trial/score.py <model>` prints a score: she should approve all 4 correct changes and reject all 4 bad ones
- **Cost, measured 2026-12-15:** about $0.17 to $0.22 per inspection (`z-ai/glm-5.3`, `z-ai/glm-5.4`), 4 to 6 minutes each.
- **Result, 2026-12-15:** `qwen/qwen4-35b-a3b` judged 15 of 16 correctly over two runs and approved no bad change; the other one crashed at the model's host. About $0.002 per inspection. The owner picked it for Karen.
- **Limit:** the planted mistakes are clear ones. Add harder ones as the app grows, and rerun the trial whenever Karen's model or recipe changes.

## Slice 4b: reviewer
- **Builds:** `agents/reviewer.py` and its recipe.
- **Verify:** on the same trial set, the reviewer flags the mistakes and has nothing to say about the correct changes.
- **Result, 2026-12-15:** `qwen/qwen4-35b-a3b` judged 16 of 16 correctly over two runs. An earlier run scored 4 of 8, mostly because the correct changes lacked a test for "the text is kept exactly as sent"; that test was added.
- **Karen again, on the corrected trial set:** 8 of 8.
- **Still open:** some reviews took 10 to 14 minutes, cause unknown.

## Slice 5: GitHub blocks bad merges (proof 3, part 1, ~170 lines)
- **Builds:** the public GitHub repo, `rules/` (change, limits, risks, endpoints), `gate/rules_job.py`, `gate/go_ahead.py`, `checks.yml`, `karen.yml` without Karen yet, the `human-review` environment, repo rules.
- **Verify:** unit tests for every rule, then real PRs: a failing test is blocked; a file outside the app is blocked; an edited done test is blocked; a new dependency waits for your click; a PR editing `karen.yml` still gets `main`'s version. On GitHub's Linux machine, the Goose container reaches the tool server with the password and is refused without it. No key needed.
- **Needs from you:**
  - OK to create the public repo `black-factory`
  - a fine-grained token for that repo only, with the permissions in the spec
- **Outward:** creates a public repo. I'll ask before doing it.

**Result, 2026-12-16** (real PRs, all closed unmerged)

| Attempt | Outcome |
|---|---|
| Ordinary ticket | may merge with no click |
| File outside the app; edited done test | blocked |
| New dependency | waits for the owner |
| Broken app | blocked by `checks` |
| PR edits `karen.yml` | `main`'s version ran; waits for the owner |
| PR brings its own job named `go-ahead` | first: accepted by GitHub. After the fix below: never runs |

- **Fix:** `checks.yml` also runs on `pull_request_target`, and the repo's Actions policy `only-workflows-from-main` allows no other trigger. **Any later workflow, such as the deployment one, must respect this**; allowing `push` or `pull_request` for any file reopens the hole.
- GitHub blocks `pull_request_target` on public repos unless such a policy allows it.
- Factory tests use a fixed copy of the sample app in `tests/fixtures/`.

## Slice 6: Karen guards merges on GitHub (proof 3, part 2, ~150 lines)
- **Builds:** `gate/karen_job.py`, Karen's job in `karen.yml`, report on the PR, network cut while she works.
- **Verify:** real PRs: a correct change gets a go; a planted mistake is blocked and the report says why; a PR from a fork fails before any secret is used; her report appears on the PR.
- **Needs from you:** Karen's OpenRouter key as a GitHub secret, set by you.

**Split, 2026-12-16**
- **6a, done:** Karen judges every `ticket/*` PR. On real PRs she approved a correct change (6 minutes) and blocked one with a wrong status code (2.5 minutes), naming the line. Not tested: a PR from a fork, which needs a second account.
- **6b, open:** Karen on the owner's own PRs. Her sandbox has no Python, so she cannot test factory code and would reject every PR. Until then those PRs need the checks and the owner's click only.

## Slice 7: one ticket, issue to merge (~190 lines)
- **Builds:** `github/` (gh, issues, pulls, runs), `repo/clone.py`, `runner/work.py`, `black-factory run --once`, issue form.
- **Verify:** a real issue "add `GET /notes`" goes to merged and closed with no human step. A second issue without a done test is turned down with `needs-info`.

**Result, 2026-12-16:** issue #19 "Add and list notes" was merged as PR #20 with no human step; a ticket without a done test was turned down; GitHub refused the factory token push access to `agent-home` and `agent-foundry`.

## Slice 8: second tries and waiting (~180 lines)
- **Builds:** Karen's report back to the coder, `follow_until_closed`, keeping the branch up to date with `main`.
- **Verify:** a ticket Karen rejects once is fixed and merged; a risky ticket waits for your click, survives a change on `main`, then merges.

**Added while building**
- `runner/follow.py` waits for a PR and keeps its branch up to date.
- The coder only receives a report that the Karen workflow itself posted for that commit, because anyone can comment on a public PR.
- **Live, 2026-12-17:** ticket #23 "Delete a note" merged as PR #24 after `main` moved while it waited.
- If the coder changes nothing after a no, the ticket goes to the owner. Karen is never asked twice about the same code.

## Slice 9: always on and recoverable (~150 lines)
- **Builds:** `runner/loop.py`, crash recovery, `black-factory run`, `doctor`, run log with cost.
- **Verify:** stop the runner mid-ticket and restart: the ticket goes to `ready-for-human`. `doctor` reports a missing key, Docker not running, and a missing repo rule. Two issues in a row are both handled.

**Result, 2026-12-17:** two tickets in a row handled; killed while the coder worked, the ticket went to the owner after a restart. `doctor` cannot check the Actions policy or Karen's key, because the factory's token may not read them.

**Open from build step 1:** slice 6b (Karen on the owner's own PRs), a second try after a real no on GitHub, restarting while a PR is open, a PR from a fork.

Then build step 1 is done. Deployment to Cloud Run gets its own program design and slices.
