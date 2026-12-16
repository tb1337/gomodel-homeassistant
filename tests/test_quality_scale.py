"""The quality scale: what Home Assistant's hassfest checks only for integrations in its core.

These tests hold what hassfest would check; the rules it checks through a flow or a setup are
held by the tests of those.
"""

import ast
import json
import re
import tomllib
from importlib import metadata
from pathlib import Path

import homeassistant
from homeassistant.util.yaml import load_yaml_dict

from custom_components.gomodel import PLATFORMS

ROOT = Path(__file__).parent.parent
INTEGRATION = ROOT / "custom_components" / "gomodel"
MANIFEST = json.loads((INTEGRATION / "manifest.json").read_text(encoding="utf-8"))
REQUIREMENTS: list[str] = MANIFEST["requirements"]

# The rules of hassfest's ALL_RULES (Home Assistant 2026.11).
RULES = {
    "action-exceptions",
    "action-setup",
    "appropriate-polling",
    "async-dependency",
    "brands",
    "common-modules",
    "config-entry-unloading",
    "config-flow",
    "config-flow-test-coverage",
    "dependency-transparency",
    "devices",
    "diagnostics",
    "discovery",
    "discovery-update-info",
    "docs-actions",
    "docs-conditions",
    "docs-configuration-parameters",
    "docs-data-update",
    "docs-examples",
    "docs-high-level-description",
    "docs-installation-instructions",
    "docs-installation-parameters",
    "docs-known-limitations",
    "docs-removal-instructions",
    "docs-supported-devices",
    "docs-supported-functions",
    "docs-triggers",
    "docs-troubleshooting",
    "docs-use-cases",
    "dynamic-devices",
    "entity-category",
    "entity-device-class",
    "entity-disabled-by-default",
    "entity-event-setup",
    "entity-translations",
    "entity-unavailable",
    "entity-unique-id",
    "exception-translations",
    "has-entity-name",
    "icon-translations",
    "inject-websession",
    "integration-owner",
    "log-when-unavailable",
    "parallel-updates",
    "reauthentication-flow",
    "reconfiguration-flow",
    "repair-issues",
    "runtime-data",
    "stale-devices",
    "strict-typing",
    "test-before-configure",
    "test-before-setup",
    "test-coverage",
    "unique-config-entry",
}

# The functions hassfest looks at, with the position of the entry.
ENTRY_FUNCTIONS = {
    "async_migrate_entry": 1,
    "async_remove_config_entry_device": 1,
    "async_remove_entry": 1,
    "async_setup_entry": 1,
    "async_unload_entry": 1,
    "async_get_config_entry_diagnostics": 1,
    "async_get_device_diagnostics": 1,
    "async_get_options_flow": 0,
}
MODULES = ["__init__", "config_flow", "diagnostics", *(str(platform) for platform in PLATFORMS)]


def _functions(module: str) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    path = INTEGRATION / f"{module}.py"
    if not path.exists():
        return {}
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    }


def _requirement(name: str) -> str:
    """Return the version a requirement of the manifest names for ``name``."""
    versions = [
        version
        for requirement in REQUIREMENTS
        for package, _, version in [requirement.partition(">=")]
        if package == name
    ]
    assert len(versions) == 1
    return versions[0]


def test_every_rule_done_todo_or_exempt() -> None:
    """The file names every rule; a rule not done says why, and the manifest claims no tier."""
    rules = load_yaml_dict(str(INTEGRATION / "quality_scale.yaml"))["rules"]

    open_without_reason = [
        name
        for name, state in rules.items()
        if state != "done"
        and not (
            isinstance(state, dict)
            and state.get("status") in {"todo", "exempt"}
            and state.get("comment")
        )
    ]

    assert set(rules) == RULES
    assert not open_without_reason
    assert "quality_scale" not in MANIFEST


def test_entry_parameter_typed() -> None:
    """Each function Home Assistant hands the entry to takes it as ``GoModelConfigEntry``."""
    taking = {
        (module, name): (functions[name], position)
        for module in MODULES
        for functions in [_functions(module)]
        for name, position in ENTRY_FUNCTIONS.items()
        if name in functions
    }

    assert taking
    for name, (function, position) in taking.items():
        annotation = function.args.args[position].annotation
        assert isinstance(annotation, ast.Name), name
        assert annotation.id == "GoModelConfigEntry", name


def test_config_entry_named_once() -> None:
    """Only ``GoModelConfigEntry`` names Home Assistant's ``ConfigEntry``, under any name."""
    users = {
        path.name
        for path in INTEGRATION.glob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if (isinstance(node, ast.Name) and node.id == "ConfigEntry")
        or (isinstance(node, ast.Attribute) and node.attr == "ConfigEntry")
        # An import of ConfigEntry under another name counts too.
        or (isinstance(node, ast.alias) and node.name.rpartition(".")[2] == "ConfigEntry")
    }

    assert users == {"coordinator.py"}


def test_requirements_typed() -> None:
    """Every library the integration requires ships its types (PEP 561)."""
    untyped = [
        requirement
        for requirement in REQUIREMENTS
        if not any(
            file.name == "py.typed"
            for file in metadata.distribution(re.split(r"[<>=!~]", requirement)[0]).files or []
        )
    ]

    assert not untyped


def test_tests_run_the_lowest_openai() -> None:
    """The tests run the openai the manifest names as its lower bound; the dev group pins it."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    pinned = [
        requirement
        for requirement in project["dependency-groups"]["dev"]
        if re.match(r"openai\b", requirement)
    ]

    assert _requirement("openai") == metadata.version("openai")
    assert pinned == [f"openai=={metadata.version('openai')}"]


def test_openai_not_newer_than_home_assistant() -> None:
    """The lower bound asks no newer openai than Home Assistant's own OpenAI integration pins."""
    components = Path(homeassistant.__file__).parent / "components"
    core = json.loads(
        (components / "openai_conversation" / "manifest.json").read_text(encoding="utf-8")
    )
    pinned = [
        version
        for requirement in core["requirements"]
        for package, _, version in [requirement.partition("==")]
        if package == "openai"
    ]

    assert len(pinned) == 1
    assert _version(_requirement("openai")) <= _version(pinned[0])


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))
