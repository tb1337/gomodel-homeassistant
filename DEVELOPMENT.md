# Developing the integration

How the integration is built, tested and released, and the rules for its code. What it does for
its users: [README.md](README.md) and [`docs/`](docs/README.md).

## Setup and checks

Open the repository in its devcontainer (`.devcontainer/`, `Dockerfile.dev`: Python 3.14, uv,
gh, Claude Code; the virtual environment lives in `/home/vscode/.local/dev-venv`). It runs
`script/setup` once (dependencies, Git hooks) and `script/bootstrap` at every start
(dependencies). Outside the devcontainer, `script/setup` creates a local `.venv` first.

```sh
uv sync
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest                    # with coverage; fails below 95 %
uv run typos
uv run yamllint .
uv run prek run --all-files      # every hook at once, as before each commit
python3 -m unittest discover -s .github/scripts   # every action is pinned to a commit
script/develop                   # Home Assistant with the integration on http://localhost:8123
```

Run all checks before every commit; `script/setup` installs them as a Git hook (`prek install`).
CI also runs hassfest, Home Assistant's own check of the integration, from its image
`ghcr.io/home-assistant/hassfest` of the release the tests run against. hassfest skips
`quality_scale.yaml` and the checks of its rules for a custom integration:
`tests/test_quality_scale.py` holds what it would check.

## Layout

| Path | Content |
| --- | --- |
| `custom_components/gomodel/` | The integration: `manifest.json` (version `0.0.0`, set from the tag on release), `__init__.py` (setup), `client.py` (the openai client on Home Assistant's httpx client, the models with their metadata, the resources the entities call, what a failure means), `coordinator.py` (whether GoModel answers and takes the key), `config_flow.py` (address and key, the reauthentication and reconfiguration, and the flows of the subentries), `diagnostics.py`, `entity.py` (the base entity of a subentry, the chat over streamed chat completions with tool calls, structures and attachments, and the reading of an attachment), `schema.py` (a structure made fit for strict structured outputs), `conversation.py` (the conversation agents), `ai_task.py` (the AI tasks that generate data, those that generate images through `/v1/images/generations` or edit the attached ones through `/v1/images/edits`, and those that evaluate through `/v1/decisions`), `stt.py` (speech to text), `tts.py` (text to speech, with the voices GoModel lists), `const.py`, `translations/` (en, de), `quality_scale.yaml` (the state of every rule; all done or exempt, Platinum in `manifest.json`), `brand/` (the icon) |
| `docs/` | The user documentation, after the `docs-*` rules of the quality scale |
| `hacs.json` | What the Marketplace reads: name, Home Assistant from 2026.11.0, a release as `gomodel.zip` |
| `tests/` | pytest with the fixtures of `pytest-homeassistant` (`hass`, `MockConfigEntry`, …); `FakeGoModel` in `tests/conftest.py` answers the client's requests; `setup_integration` in `tests/__init__.py` sets an entry up; `tests/ruff.toml` adjusts the rules for tests |
| `config/` | The Home Assistant of `script/develop`: only `configuration.yaml` is in git |
| `script/` | `setup`, `bootstrap`, `develop` (Home Assistant with the integration on port 8123) |
| `.github/` | Workflows (`ci.yml`, `release.yml`, Release Drafter, labels, stale, lock), labels, templates, `scripts/` (the test of the action pins) |

## Rules for the code

- The integration talks to GoModel only through the openai client (`AsyncOpenAI` on Home
  Assistant's shared httpx client); no HTTP of its own and no client library of its own.
  `client.py` takes the resources it uses straight from their modules, as the client would import
  them lazily inside the event loop, and has a new client read the platform for its headers in
  the executor, as the client would read it at its first request.
- `manifest.json` requires `openai>=<version>`, the openai Home Assistant's own OpenAI
  integrations pin in the minimum Home Assistant. A lower bound, not a pin: Home Assistant's
  integrations pin openai themselves, and a pin of its own would fight theirs. The dev group of
  `pyproject.toml` pins that lowest openai exactly, so the tests run the oldest openai a user can
  have; a test holds manifest, pin and Home Assistant's own pin together. Renovate leaves openai
  alone: it is raised by hand with the minimum Home Assistant.
- Home Assistant comes with `pytest-homeassistant`, one package per Home Assistant release, which
  pins `homeassistant` exactly. The dev group pins `pytest-homeassistant` exactly too, and a test
  holds the tag of the image of hassfest equal to `homeassistant` in `uv.lock`, so the upkeep of
  the lock cannot raise Home Assistant alone; Renovate raises pin, lock and image together, to
  the newest release without the days it waits for other updates. The integration depends on
  Home Assistant's `conversation`, whose requirements the dev group adds (`hassil`, …): Home
  Assistant brings them only with its core; for `tts` also `mutagen` and `ha-ffmpeg`.
- The minimum Home Assistant is raised by hand only; `hacs.json` is its one source. A test ties
  the README, the pages of `docs/`, `.github/release-drafter.yml`, `CLAUDE.md` and this file to
  it and keeps the pin in `pyproject.toml` from falling below it. CI tests twice: against
  `uv.lock` (the newest release) and, in `tests-minimum`, against the minimum of `hacs.json`.
- The integration aims at the highest tier of Home Assistant's quality scale (Platinum);
  `quality_scale.yaml` holds the state of every rule, an exempt one with a comment why; a test
  holds every rule done or exempt and Platinum in `manifest.json`. Nobody else checks the tier:
  a rule is `done` only with the code, the tests and the documentation it asks for. mypy runs with
  what Home Assistant adds to strict for its own integrations (`pyproject.toml`), but for its two
  plugins: the integration builds no pydantic models, and `enum_identity_compare` only the
  repository of the core has.
- The config entry is `GoModelConfigEntry` everywhere; only `coordinator.py` names Home
  Assistant's `ConfigEntry`. A new entry is titled by the host of its address, without
  credentials; a new address retitles an entry that still has that title.
- The coordinator asks for the models (`GET /v1/models`) at setup, then hourly while GoModel
  answers and every minute while it does not; Home Assistant refreshes a coordinator on its
  interval only while an entity listens to it. A refused key (401, 403) starts the
  reauthentication. The coordinator and the flows ask once (`without_retries`): the coordinator
  tries again by itself, and a flow shows its error at once. Only a request of an entity is
  tried again by the client.
- Each entity belongs to a subentry, one kind of subentry per kind of entity; the subentry is
  its device (a service) and names it after its model. An entity sends every request through
  `GoModelEntity._request`, which tells the coordinator what the answer says about GoModel: a
  refused key refreshes it, no answer marks it down, any other answer marks it up.
- A subentry offers the models whose metadata in GoModel (`metadata.modes` of `GET /v1/models`)
  names one of its modes, and those without modes.
- Ruff (`select = ["ALL"]`) and mypy (`strict`) report nothing on new or changed code. The scripts
  of the workflows follow Ruff's rules too, for the Python 3.12 of the runners
  (`.github/scripts/ruff.toml`).
- No suppressions (`# noqa`, `# type: ignore` and the like): fix the cause. Only `# noqa: F401` on
  a re-export in an `__init__.py` is allowed without asking.
- Dependencies in `pyproject.toml` state lower bounds only, except openai (pinned to the manifest's
  lower bound) and `pytest-homeassistant` (pinned exactly); `uv.lock` pins the development
  environment.
- No `from __future__ import annotations`, as in Home Assistant's core.
- Keep try clauses minimal: wrap only the statement that can raise, catch only the expected
  exceptions. An `@asynccontextmanager` always uses `try`/`finally`.
- Docstrings and comments say briefly what the code does. A comment is one short line or none, in
  code a full sentence ending with a period (a label after a rule code in a configuration file
  may stay short); no section or divider comments. Docstrings: a one-line summary, Google-style
  `Args:` where it helps; private `_` symbols one or two lines. No `Example::` blocks.

## Releases

The repository carries the version `0.0.0`; the labels of the pull requests decide the next one
(`breaking-change` or `major`: major; `new-feature` or `minor`: minor; else patch). Publishing a
release on GitHub runs `.github/workflows/release.yml`: it sets the version from the tag in
`manifest.json`, packs `custom_components/gomodel` as `gomodel.zip` and attaches it to the
release, which the Marketplace downloads (`hacs.json`: `zip_release`).

The integration is in the Marketplace's catalog (`hacs/default`). CI runs the check the catalog
asks for (`hacs/action`), without ignored checks.

Renovate collects its updates (`renovate.json`): every non-major update of the development
dependencies (the dev group, the devcontainer, the hooks of prek) in one pull request, every
non-major update of the actions in another; majors come one by one, Home Assistant (the pin of
`pytest-homeassistant` and the image of hassfest) in a pull request of its own, the lock file
once a month. Python stays 3.14, as Home Assistant: Renovate proposes no newer interpreter.

Every action in a workflow is pinned to its commit with the version in a comment
(`uses: actions/checkout@<sha> # v7.0.1`, which Renovate updates); a test in `.github/scripts`
fails on a tag.
