# black-factory: deployment to Azure Container Apps

- **Size:** Large
- **Status:** first approved 2026-12-17 for Google Cloud Run with staging, production and the owner's click. **2026-12-18: changed by the owner** to Azure Container Apps, one copy called `prod`, and no click: Karen's go releases. Approved by the owner 2026-12-18. See "Changes since the first version"
- **Builds on:** `2026-12-14-black-factory-design.md`, section "Deployment to production". Where this document differs, the difference is listed under "Changes to the approved spec"

# Part 1: Product brief

## Problem
- Merged code stops at `main`. Nothing runs anywhere, so the factory has not shipped anything yet.

## Success
- Merging a ticket's PR puts that exact build in `prod` with no human step, if Karen says go.
- Karen tests the new version while it runs at Azure, before anyone else gets it. Without her go it never gets traffic.
- A new version that does not start never receives traffic. One that fails right after the switch is replaced by the previous version without help.
- Only the owner can open `prod`, besides the factory's own release jobs.
- A second app needs a setting in its `factory.toml` and one setup command, no factory code change.

## Scope
- **In:** `notes-api` on Azure Container Apps, one copy `prod`, Karen on the new version before the switch, going back to the previous version, opening the private app from the PC, a setup command, a budget alert.
- **Out:** databases, public access, own web address, app secrets, other hosts, monitoring after the release, load tests, a staging copy, a click before release.
- **Screens:** none. GitHub's Actions page and one terminal command.

## What the owner sees
```
PR #31 merged
  deploy #31   build ok > new version ok > Karen: go > traffic switched
               notes-api now runs PR #31

> black-factory open notes-api
  notes-api is at http://localhost:8080 (Ctrl+C to stop)
```
If something fails, or Karen says no, an issue labelled `ready-for-human` says which step failed and links to the run. `prod` stays as it was.

## Decided by the owner
- Azure Container Apps (2026-12-18). It replaces Google Cloud Run, chosen 2026-12-17; Google wanted a ₹10,000 prepayment.
- One deployment only, called `prod`; no staging copy (2026-12-18).
- No click before release: Karen tests the new version, and her go switches it on for everyone (2026-12-18).
- The app is private to the owner (2026-12-17).
- Region: East US, `eastus` (2026-12-18).
- Images are kept in GitHub's image store and are public (2026-12-18).
- Opening the app: our own small forwarder on the PC, `black-factory open` (2026-12-18).
- Budget alert: ₹400 a month (2026-12-17).
- The subscription is a free trial with a spending limit. The owner upgrades it to pay-as-you-go before the trial ends, or Azure switches everything off.

## Approaches considered
**Copies and release** (2026-12-18)
| Way | Trade-off |
|---|---|
| **One copy; Karen tests the new version without traffic; her go switches it on** (owner's choice) | Seamless, and the real running build is checked. Once there is a database, her tests would touch real data |
| One copy; `/health` only, then traffic | Simplest. Only the check before the merge protects `prod` |
| Staging and production, owner clicks (first version) | Safest; the owner did not want the click or two copies |

**Host** (2026-12-18)
| Host | Trade-off |
|---|---|
| **Azure Container Apps** (owner's choice) | Free monthly allowance, no prepayment. Limiting the copy to named identities is documented but not proven |
| Google Cloud Run | Google asked for a ₹10,000 prepayment |
| Own PC with a private network | ₹0, but up only while the PC is on |
| Fly.io | About $2 to $4 a month |

# Part 2: Architecture

## Components

| Component | Runs on | New? | Job |
|---|---|---|---|
| Deploy workflow | GitHub Actions | new | Runs the steps below after a merge |
| App image recipe | `black-factory` repo | new | One Dockerfile that builds any app in `apps/` |
| Image store | GitHub's image store (`ghcr.io`) | new | Keeps the builds, public, free |
| `<app>-prod` | Azure Container Apps | new | The one copy, behind Azure's sign-in |
| Setup command | Owner's PC | new | Creates everything in Azure and GitHub |
| Karen | GitHub Actions | extended | Second job: test the new version while it runs, through one tool that calls it |

```
image/app/Dockerfile                        NEW  builds any app
.github/workflows/deploy.yml                NEW  the steps, their order and their permissions
src/black_factory/
  commands/                                 NEW  the commands, moved out of cli.py
  deploy/                                   NEW  which apps changed, is the go real, release order
  targets/container_apps/                   NEW  everything that knows Azure
  agents/recipes/                           one new recipe: Karen on a running app
apps/<name>/factory.toml                    gains a [deploy] section
```
Dependencies go one way: `cli` > `commands` > `deploy` > `targets`. Only `targets/container_apps` and the workflow's login step know Azure.

## Main flow
1. A PR is merged into `main`. The workflow starts on "PR closed" and stops at once if the PR was not merged or came from a fork.
2. **Check the go.**
   - `checks` and `go-ahead` must have passed on the PR's last commit, both reported by GitHub Actions.
   - The merged files must be identical to the ones in that commit, so what ships is what was judged.
   - Then list the apps whose files changed, leaving out `docs/` and apps without a `[deploy]` section. None: done.
3. **Build** each app's image once, from the merge commit of this PR. The current `main` may already be newer.
4. **New version.** Store the image in `ghcr.io` and add it to `<app>-prod` by its fingerprint (digest), without traffic, with a label of its own, `pr-<number>`. The label gives it its own address. Check `/health` there.
5. **Karen's copies.** Two more versions of the same image, also without traffic and with labels of their own, one for each of her tries. So her test notes never end up in the version that gets traffic.
6. **Karen** tests her copy from the outside. A no is final.
7. **Switch.** On her go: stop if `prod` already runs a newer build. Otherwise send all traffic to `pr-<number>` and check `/health` at the main address.
8. If that check fails, send traffic back to the previous version.
9. Karen's copies are switched off at the end, whatever happened.
10. Any failure in steps 2 to 8, Karen's no included, opens an issue labelled `ready-for-human`.

The runner does not wait for deployments. It takes the next ticket after the merge, as today.

If one PR changes two apps, both go through the steps together and one failure stops both. Tickets never do this, because a ticket can touch only one app.

**Starting it again:** GitHub's "Re-run failed jobs". There is no separate deploy button, because the Actions policy allows only the one trigger, and loosening it would reopen the fake `go-ahead` hole.

**Going back later:** the owner switches traffic to an earlier version in the Azure portal or with one `az containerapp ingress traffic set` command. The README will show it.

## Karen on the new version
**What is new compared with her check before the merge**
- She tests the real running build at Azure, not a local build.
- She tests the whole app, not one ticket: every endpoint in `openapi.json` against the spec, and the ticket's plan item. This also covers the owner's own PRs that change an app, where she is skipped before the merge today.
- Parts of the plan that are not built yet do not count against a build. `openapi.json` lists only what exists.
- Her go is now the last gate before everyone gets the build. Nobody else looks.

**How she reaches a private copy without holding a key**
```
Karen  -->  tool `call_app`, outside her container  -->  her copy of the new version at Azure
no login     adds a short-lived login                     accepts the owner's directory only
```
- The tool sends one request to her copy's own address and returns the answer. It cannot call anything else and does not follow redirects.
- It is her only tool in this job. She has no sandbox and does not see the code: she judges the app from the outside, as a caller would.

**Her answer**
- Same report and same script decision as before the merge. A crash gets one more try, on the second copy. A real no is final.
- Her report is posted on the PR. A re-run finds a no there and stops, so re-running cannot fish for a yes. The same rule is added to her check before the merge, where it is missing today. To go on, fix the app or the documents through a new PR.

## Keeping the app private
- `<app>-prod` has Azure's built-in sign-in turned on, with Microsoft Entra ID. A request without a valid login gets 401 before the app sees it; there is no sign-in page.
- The copy has its own Entra app registration and accepts only logins issued for it by the owner's own directory. That directory holds the owner and the factory's identities, nobody else.
- The copy also lists the identities it admits, by their fixed ids: the owner, the deployer and the tester. Anyone else gets 403. Azure's setting for this exists for Container Apps (`allowedPrincipals`), but only App Service documents that it is enforced, so this is tested first. If it is not enforced, the directory limit still holds.
- The copy is reachable from the internet, so GitHub's machines can call it. The sign-in is what keeps it private.
- Every version's label address is behind the same sign-in.

## Who can do what at Azure
GitHub logs in without a stored key. Azure checks GitHub's signed statement of which repo and which environment the job runs in (a federated credential on a managed identity).

| Identity | Used by | May | May not |
|---|---|---|---|
| Deployer | environment `prod` | add versions to `<app>-prod`, move its traffic and labels, call it | change the sign-in or who may log in |
| Tester | environment `prod-test` | get a login for `<app>-prod` | change anything at Azure |
| App | the running containers | nothing | it has no identity |
| Owner | the PC | everything, run the setup | |

- The deployer gets a role of our own, limited to its one app, that leaves out the sign-in settings (`authConfigs`).
- The tester's login would also work on the live address. Only `call_app` keeps Karen on her copy; the job's code is ours, not hers.
- Azure accepts only this repo, by its fixed number and not its name, and each identity only from its own environment. The subject must match exactly.
- Both environments accept jobs from `main` only. Neither has a reviewer.
- **The build job has no Azure access and no secrets.** Building runs code written by agents and by the authors of crates. It hands the finished image to the next job, which pushes it to `ghcr.io` without running it, using the workflow's own token with `packages: write`.
- No release job can turn off the sign-in or change who may log in. Only the setup command, run by the owner, does that.

## Setup command
`black-factory cloud setup --app <name>`, run by the owner on the PC:
- Shows what it will create and asks before it starts. Running it twice changes nothing.
- Creates the resource group, the Container Apps environment without stored logs, identities, role, app registration, budget alert and the private copy, filled with Microsoft's sample app until the first release.
- Names the subscription in every call.
- Creates the GitHub environments and their settings, with the owner's own GitHub login.
- A second app: the same command with its name.

## Opening the private app
- `black-factory open <app>` starts a small forwarder on the PC, at `localhost:8080` only. It adds the owner's login to each request and passes the answer back.
- The login comes from the owner's `az` sign-in, for that copy's registration only. The setup lets the Azure command line ask for it.

## Settings
```toml
# apps/notes-api/factory.toml
[deploy]
target = "container-apps"
```
- Subscription, directory, region and the identities' ids are GitHub variables, not code. None of them is a secret.
- Each version runs at most 1 container and stops when unused. Notes live in memory, so two containers would show different notes. It also limits cost.

## Public repo: what must not leak
- The workflow logs are public. No step prints a login, an access list or the app's answers; only status codes. Karen's report on the PR describes the app's behaviour, as before the merge.
- The owner's email address is never in the repo or a log. Only the setup command uses it, on the PC.
- The images are public. They hold only the app, built from the public code, and no secret.
- The app's addresses may become known. Azure refuses everyone without a login before the app sees the request.

## Cost
- Expected: about $0 a month at this usage.
  - Container Apps does not charge while scaled to zero, and has a monthly free allowance (180,000 vCPU-seconds, 360,000 GiB-seconds, 2 million requests).
  - Public images in `ghcr.io` are free.
  - No logs are stored, so there is no log charge. Live log streaming still works.
- Azure's own image store is not used: it costs about $5 a month, more than the budget.
- A budget alert warns by email at ₹400, or the same amount in the subscription's currency. It does **not** stop spending. During the trial, the spending limit does.
- Karen's job uses OpenRouter credit for every merge that changes an app.

## Changes to the approved spec
1. **No separate smoke tests per app.** The fixed check is `/health`; Karen tests the rest. Tests written by the app would run next to a login, and they already ran before the merge.
2. **The new version is checked before it gets traffic.** The spec checked only afterwards.
3. **Targets live in `src/black_factory/targets/`,** not in a top folder `deploy/`, so they are tested and typed like the rest.
4. **Karen judges the running app from the outside only,** without code or tests. She already checked those before the merge.
5. **No second answer after a no.** Re-running Karen on the same build or commit stops at once, also before the merge.
6. **Issue on every failed step,** not only after a failed production check.
7. **No staging and no click** (owner, 2026-12-18). The spec had staging first and the owner's click before production. Karen's go on the running new version replaces both.

## Changes since the first version (2026-12-18)
- Host: Azure Container Apps in East US, not Cloud Run in Mumbai.
- One copy, `<app>-prod`, not `<app>-staging` and `<app>`. GitHub environments `prod` and `prod-test`, not `staging`, `staging-test` and `production`.
- No click: Karen's go switches traffic.
- Images in `ghcr.io`, public, not in Google's image store.
- Privacy by Azure's built-in sign-in and an app registration, not by Google's access list.
- Opening the app by our own forwarder, not Google's proxy.
- The `[deploy] target` is `container-apps`. Slice 1b set `cloud-run`; slice 2a changes it.

## Accepted risks
- **Nobody but Karen sees a build before everyone does.** A mistake she misses goes live. The check before the merge and `/health` still apply, and going back is one command.
- **Notes are lost** at each release and whenever the app stops after being idle. Needs a database, a later step.
- **With a database later,** Karen's copies would share real data unless each gets an empty one. To be designed with the database.
- Going back restores the app, not its data. This matters once there is a database.
- A bad build stays on `main` until a new ticket fixes it. `prod` keeps the previous version.
- Nothing watches `prod` after the release.
- The owner can still change the workflow or the settings. Same limit as in the main spec.
- **The app sees the caller's login** (checked 2026-12-18: Azure passes `Authorization` on). Google removed it. A login is valid for this one copy and about one hour.

## To prove first
Not confirmed by documents alone. Slices 2a and 2b test these before anything depends on them:
- that GitHub's signed statement for this trigger, with the repo's fixed-number subject, matches the federated credential exactly; if not, Azure refuses the login
- that a job outside its environment, or from a branch, is refused by Azure: not tested live (owner, 2026-12-18); Azure trusts only the exact statement with the environment
- that a request without a login gets 401, also at a label's address: done in 2a
- that an identity not on the copy's list gets 403
- that the factory's identities' logins pass the sign-in: they come in an older format than personal ones, so the setup sets which format the copy accepts
- that the deployer's role cannot change the sign-in settings; it can change the ingress, which Azure keeps inside the app (owner accepted, 2026-12-18)
- whether the app receives the `Authorization` header: it does (2a)
- that `az` on the PC can get a login for the copy, for `open`: done in 2a
- that the first image pushed to `ghcr.io` can be made public once by the owner; new packages start private, and Azure could not fetch them without a stored key

## How each success line is met
| Success line | Met by |
|---|---|
| Merge reaches `prod` alone, on Karen's go | Steps 1 to 7 |
| Karen tests the running build first | Steps 5 and 6; the switch job needs her result |
| Broken version gets no traffic, or is replaced | Steps 4, 7 and 8 |
| Private | Built-in sign-in, set only by the setup command |
| Second app without code change | `[deploy]` section and the setup command |

## Open decisions for the owner
| Detail | Proposal |
|---|---|
| Trial end | Upgrade to pay-as-you-go before the trial ends; no upfront payment |
| Names | Resource group and environment `black-factory`; app `notes-api-prod` |

## Facts checked
**2026-12-18, Microsoft and GitHub docs**
- Container Apps:
  - the free monthly allowance applies to every subscription type
  - an environment can store no logs (`--logs-destination none`)
  - a label gives a version its own address, also with 0% traffic
  - the built-in sign-in can answer 401 instead of redirecting
  - the sign-in can be given lists of admitted applications and identities (`allowedApplications`, `allowedPrincipals`); its docs do not say they are enforced, App Service's docs say they are (403)
  - the sign-in does not check app roles; the app would have to
- Azure's image store, Basic tier: about $0.167 a day.
- A free trial account is switched off after 30 days unless upgraded.
- GitHub: public packages are free, and a workflow can push them with its own token and `packages: write`. A package takes the repo's access rights, not its visibility.
- Entra: a federated credential's subject must match exactly; no wildcards.

**2026-12-18, this subscription**
- Free trial, spending limit on.
- Container Apps is offered in East US. Its resource provider is not registered yet; the setup registers it.

**2026-12-17, still valid**
- GitHub docs: this trigger takes the workflow from `main`, and its commit is the newest on `main`, not the merged one.
- This repo: GitHub already uses the fixed-number form of the repo's identity.
