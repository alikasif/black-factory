# black-factory

Turns a ticket into merged code for small Rust web apps. A coder writes the change, a
reviewer reads it, and Karen checks it against the approved spec, design and plan.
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

## Change it

- `uv run pytest` runs the free tests. They need Docker.
- `uv run pytest -m live` uses paid models. Run it after every Goose upgrade.
- `uv run python tests/trial/score.py karen <model>` scores a model as Karen. Run it
  whenever her model or her instructions change.
- Workflows may only use the trigger `pull_request_target`. The repository's Actions
  policy refuses every other one, because a PR could otherwise fake the checks.
