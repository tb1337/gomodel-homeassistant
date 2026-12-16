# CLAUDE.md

gomodel-homeassistant is the Home Assistant integration (domain `gomodel`) of GoModel
(`ENTERPILOT/GOModel`), an OpenAI-compatible AI gateway, installed through Home Assistant's
Marketplace; it talks to GoModel only through the openai client. Python 3.14 only, Home
Assistant 2026.11 or newer.

## Knowledge

There is no knowledge vault. Each piece of knowledge has one home:

| Where | For | Content |
| --- | --- | --- |
| `README.md`, `docs/` | users (GitHub, the Marketplace) | what the integration does; how to install, set up and use it |
| `DEVELOPMENT.md` | developers | how the code is built, tested and released; its rules |
| docstrings, comments | developers | what the code does, briefly |
| pull requests | the maintainer and Claude | why a change was made |

## Rules

- Plan first and wait for approval, then build in the chat; ask when a decision is missing.
- Push, open a pull request or merge only when asked; merge as a squash with green CI. A pull
  request carries one label of `.github/labels.yml` and fills `## Release notes` when a user
  notices it.
- A change a user notices changes its page in `docs/` in the same pull request.
- This repository is public: no real data, only made-up values (no real hosts, keys or model
  names of a real setup).
- New dependencies need agreement.
- Chat in German; code, commits, pull requests and documentation in English.
- Small, separate commits. Keep answers short.

## Checks

Before every commit (`script/setup` installs them as a Git hook):

```sh
uv run prek run --all-files                       # Ruff, mypy, pytest (coverage ≥ 95 %), typos, yamllint
python3 -m unittest discover -s .github/scripts   # every action is pinned to a commit
```

## Layout

| Path | Content |
| --- | --- |
| `custom_components/gomodel/` | the integration ([DEVELOPMENT.md](DEVELOPMENT.md)) |
| `docs/` | the user documentation |
| `tests/` | pytest with the fixtures of `pytest-homeassistant` |
| `config/`, `script/` | the Home Assistant of `script/develop`; setup |
| `.github/` | workflows, labels, templates, `scripts/` |
| `.devcontainer/`, `Dockerfile.dev` | the devcontainer |
