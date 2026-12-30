"""The translations: both languages agree, and every text the code asks for exists."""

import ast
import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.config_entries import SOURCE_USER
from pytest_homeassistant.common import MockConfigEntry

from custom_components.gomodel.config_flow import GoModelConfigFlow
from custom_components.gomodel.const import DOMAIN

from . import setup_integration

if TYPE_CHECKING:
    from collections.abc import Iterator

    from homeassistant.core import HomeAssistant

INTEGRATION = Path(__file__).parent.parent / "custom_components" / "gomodel"
LANGUAGES = ("en", "de")
STRINGS: dict[str, Any] = {
    language: json.loads((INTEGRATION / "translations" / f"{language}.json").read_text("utf-8"))
    for language in LANGUAGES
}
PLACEHOLDER = re.compile(r"\{(\w+)\}")
RAISED = re.compile(r"(Error|Failed|NotReady)$")


def _flat(node: Any, path: tuple[str, ...] = ()) -> dict[tuple[str, ...], str]:
    """Return the texts of a translation file by the path of their keys."""
    if isinstance(node, dict):
        return {k: v for key, child in node.items() for k, v in _flat(child, (*path, key)).items()}
    return {path: node}


def _names(text: str) -> set[str]:
    return set(PLACEHOLDER.findall(text))


def _modules() -> Iterator[tuple[str, ast.Module]]:
    for path in sorted(INTEGRATION.glob("*.py")):
        yield path.name, ast.parse(path.read_text(encoding="utf-8"))


def _constants(nodes: Iterator[ast.AST]) -> set[str]:
    found: set[str] = set()
    for node in nodes:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.add(node.value)
    return found


def _returned(name: str) -> set[str]:
    """Return the texts a function of the integration returns as constants."""
    return _constants(
        node.value
        for _, tree in _modules()
        for function in ast.walk(tree)
        if isinstance(function, ast.FunctionDef) and function.name == name
        for node in ast.walk(function)
        if isinstance(node, ast.Return) and node.value is not None
    )


def _classes(tree: ast.Module, flow: type) -> Iterator[ast.ClassDef]:
    """Return the classes of the config flow's module a subentry's flow is made of."""
    classes = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)}
    return (classes[base.__name__] for base in flow.__mro__ if base.__name__ in classes)


def _fetch_aborts(tree: ast.Module, flow: type) -> set[str]:
    """Return the reasons a subentry's flow stops with as it fetches the models."""
    return _constants(
        node.value
        for class_ in _classes(tree, flow)
        for function in class_.body
        if isinstance(function, ast.AsyncFunctionDef) and function.name == "_fetch_models"
        for node in ast.walk(function)
        if isinstance(node, ast.Return) and node.value is not None
    )


def _field_errors(tree: ast.Module, flow: type) -> set[str]:
    """Return the errors a subentry's flow shows at a field of a form."""
    return _constants(
        node.value
        for class_ in _classes(tree, flow)
        for node in ast.walk(class_)
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Subscript)
            and isinstance(target.value, ast.Name)
            and target.value.id == "errors"
            for target in node.targets
        )
    )


def _dict_keys(node: ast.AST) -> set[str]:
    return _constants(
        key
        for child in ast.walk(node)
        if isinstance(child, ast.Dict)
        for key in child.keys
        if key is not None
    )


def _keys(node: ast.expr) -> set[str]:
    """Return the keys a ``translation_key`` expression may name."""
    match node:
        case ast.Constant(value=str() as value):
            return {value}
        case ast.IfExp():
            return _keys(node.body) | _keys(node.orelse)
    pytest.fail(f"The test cannot read the translation key {ast.unparse(node)}")


def _raises() -> Iterator[tuple[set[str], set[str]]]:
    """Return the keys and the placeholders of each exception the code raises with a key."""
    for _, tree in _modules():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            match node.func:
                case ast.Name(id=name) | ast.Attribute(attr=name) if RAISED.search(name):
                    pass
                case _:
                    continue
            arguments = {keyword.arg: keyword.value for keyword in node.keywords}
            if "translation_key" in arguments:
                placeholders = arguments.get("translation_placeholders")
                yield (
                    _keys(arguments["translation_key"]),
                    _dict_keys(placeholders) if placeholders is not None else set(),
                )


def _keyword_constants(module: str, argument: str) -> set[str]:
    tree = ast.parse((INTEGRATION / module).read_text(encoding="utf-8"))
    return _constants(
        keyword.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        for keyword in node.keywords
        if keyword.arg == argument
    )


def test_languages_have_the_same_keys() -> None:
    """German has every text English has, and no other."""
    english, german = (set(_flat(STRINGS[language])) for language in LANGUAGES)

    assert english - german == set()
    assert german - english == set()


def test_languages_have_the_same_placeholders() -> None:
    """A text names the same placeholders in both languages."""
    english, german = (_flat(STRINGS[language]) for language in LANGUAGES)

    differing = {
        ".".join(key): (_names(english[key]), _names(german[key]))
        for key in english.keys() & german.keys()
        if _names(english[key]) != _names(german[key])
    }

    assert not differing


@pytest.mark.parametrize("language", LANGUAGES)
def test_exceptions_have_their_texts(language: str) -> None:
    """Each key the code raises has a text, which names only placeholders the code fills."""
    texts = {key: value["message"] for key, value in STRINGS[language]["exceptions"].items()}
    raised = list(_raises())
    used = set().union(*(keys for keys, _ in raised))

    assert used
    assert used <= texts.keys()
    for key in used:
        filled = set().union(*(names for keys, names in raised if key in keys))
        assert _names(texts[key]) <= filled, key


@pytest.mark.parametrize("language", LANGUAGES)
def test_flows_have_their_texts(config_entry: MockConfigEntry, language: str) -> None:
    """The steps, aborts and errors of the config flow and of each subentry's flow have texts."""
    config = STRINGS[language]["config"]
    subentries = STRINGS[language]["config_subentries"]
    tree = ast.parse((INTEGRATION / "config_flow.py").read_text(encoding="utf-8"))
    raised = {
        value.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Dict)
        for key, value in zip(node.keys, node.values, strict=True)
        if isinstance(value, ast.Constant)
        and isinstance(value.value, str)
        and isinstance(key, ast.Constant)
        and key.value == "base"
    } | _returned("connect_error")
    steps = set(config["step"]).union(*(set(flow["step"]) for flow in subentries.values()))
    subentry_aborts = _returned("connect_error") | {"reconfigure_successful"}

    assert _keyword_constants("config_flow.py", "step_id") <= steps
    assert _keyword_constants("config_flow.py", "reason") <= set(config["abort"])
    assert raised <= set(config["error"])
    flows = GoModelConfigFlow.async_get_supported_subentry_types(config_entry)
    assert subentries.keys() == set(flows)
    for kind, flow in subentries.items():
        aborts = subentry_aborts | _fetch_aborts(tree, flows[kind])
        assert {"entry_type", "initiate_flow", "step", "abort"} <= flow.keys(), kind
        assert flow["initiate_flow"].keys() == {"user", "reconfigure"}, kind
        assert aborts <= flow["abort"].keys(), kind
        assert _field_errors(tree, flows[kind]) == set(flow.get("error", {})), kind


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.usefixtures("gomodel")
async def test_forms_have_their_texts(
    hass: HomeAssistant, config_entry: MockConfigEntry, language: str
) -> None:
    """Each field of a form has a label and a description; no text names an unfilled placeholder."""
    assert await setup_integration(hass, config_entry)
    forms = [
        (
            "config",
            await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER}),
        ),
        ("config", await config_entry.start_reauth_flow(hass)),
        ("config", await config_entry.start_reconfigure_flow(hass)),
        *[
            (
                kind,
                await hass.config_entries.subentries.async_init(
                    (config_entry.entry_id, kind), context={"source": SOURCE_USER}
                ),
            )
            for kind in GoModelConfigFlow.async_get_supported_subentry_types(config_entry)
        ],
    ]
    strings = STRINGS[language]

    for kind, result in forms:
        section = strings["config"] if kind == "config" else strings["config_subentries"][kind]
        assert result["type"] == "form", kind
        step = section["step"][result["step_id"]]
        filled = set(result["description_placeholders"] or {})
        assert result["data_schema"] is not None
        assert {str(key) for key in result["data_schema"].schema} <= step["data"].keys()
        assert {str(key) for key in result["data_schema"].schema} <= step["data_description"].keys()
        for text in (value for path, value in _flat(step).items() if path[0] != "data"):
            assert _names(text) <= filled, result["step_id"]
        for text in section.get("error", {}).values():
            assert _names(text) <= filled, result["step_id"]
