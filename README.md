# black-factory

Turns a ticket into merged code for small Rust web apps. A coder writes the change, a
reviewer reads it. A checklist writer, who never sees the code, lists from the approved
spec, design and plan what must be true; Karen must prove every item on that list.
GitHub merges it only with her go. Risky changes also wait for the owner.

## Run it

Needs Docker, [uv](https://docs.astral.sh/uv/), git and the GitHub command `gh`.

1. Copy `.env.example` to `.env` and fill it in.
2. `uv run black-factory doctor` checks the setup.
3. `uv run black-factory run` works on tickets until you stop it with Ctrl+C.
   `--once` stops after one ticket.

Write a ticket with the issue form and add the label `ready-for-agent`. The label then
shows where it stands:

| Label | Meaning |
|---|---|
| `factory-working` | being worked on |
| `needs-info` | turned down; the comment says why |
| `ready-for-human` | the factory could not finish; the comment says why |

Each ticket's agent conversations and costs are kept in `~/.black-factory/runs`.

## Release it

An app with a `[deploy]` section in its `factory.toml` runs at Azure Container Apps,
as one private copy, `<app>-prod`. Only logins from the owner's Azure directory get in;
everyone else gets 401.

Needs the Azure command line `az`, signed in with `az login`, and your own `gh` login.

- `uv run black-factory cloud setup --app <app>` shows what it will create at Azure and
  GitHub and asks before it starts. Running it again changes nothing. Besides the copy,
  it makes two logins without keys (one for releasing, one for Karen's tests), each
  trusted only from its GitHub environment (`prod`, `prod-test`), and a budget alert
  that emails the subscription's owners.
- `uv run black-factory open <app>` serves the private app at `http://localhost:8080`,
  adding your login to each request.

After a merge that changes a deployed app, the workflow `Deploy`:

1. pushes its image to `ghcr.io/alikasif/black-factory/<app>`;
2. adds it as a new version without traffic, named after the PR
   (`<app>-prod--pr-<number>`), plus four copies for the tests;
3. tests the copies: Schemathesis checks one against `openapi.json` (the contract
   tester), the UAT tester uses another as a person would, and Karen tests a third
   against a checklist written from the merge commit's documents, reading both
   testers' reports. A failed tester is a no. Her report and the checklist are
   posted on the PR;
4. on her go, moves all traffic to the new version. If `/health` fails right after,
   the previous version gets the traffic back. The copies are switched off.

A no from Karen, or any failed step, leaves `prod` as it was, and opens an issue
labelled `ready-for-human` that names the failed steps and links the run. A re-run
that stops again adds to that issue. Releases run one at a time.

**Going back by hand:** list the versions, then give one of them all traffic.

```
az containerapp revision list --name <app>-prod --resource-group black-factory --output table
az containerapp ingress traffic set --name <app>-prod --resource-group black-factory --revision-weight <version>=100
```

**Once per app:** GitHub makes a new image package private, and Azure cannot fetch a
private image. After the first release fails for that reason, open the package on
GitHub, choose Package settings, Change visibility, Public, then "Re-run failed jobs".

## Change it

- `uv run pytest` runs the free tests. They need Docker.
- `uv run pytest -m live` uses paid models. Run it after every Goose upgrade.
- `uv run python tests/trial/score.py karen <model> <checklist model>` scores a model
  as Karen, on checklists by the second model. Run it whenever her model, the
  writer's model or their instructions change.
- `uv run python tests/trial/score.py contract` runs the contract tester on each
  change (free); `score.py uat <model> [part]` scores a model as the UAT tester.
- The repository variables `KAREN_MODEL`, `CHECKLIST_MODEL` and `UAT_MODEL` name the
  models on GitHub. A Karen job with one of them empty fails.
- Workflows may only use the trigger `pull_request_target`. The repository's Actions
  policy refuses every other one, because a PR could otherwise fake the checks.
