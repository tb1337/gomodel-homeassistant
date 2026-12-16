"""AI tasks that evaluate: typed questions answered by GoModel's decisions."""

import json
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.components import ai_task, media_source
from homeassistant.exceptions import HomeAssistantError

from . import setup_integration
from .const import DECISION_MODEL

if TYPE_CHECKING:
    from pathlib import Path

    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

    from .conftest import FakeGoModel

ENTITY = "ai_task.example_provider_example_decision"

QUESTIONS: dict[str, ai_task.EvaluationQuestion] = {
    "occupied": {"type": "noul", "instructions": "Is someone home?"},
    "room": {
        "type": "choice",
        "instructions": "Which room?",
        "criteria": {"kitchen": "Where food is made", "office": "Where work is done"},
    },
    "comfort": {
        "type": "score",
        "instructions": "How comfortable is it?",
        "criteria": ["Cold", "Fine", "Warm"],
    },
}

PREDICATE: dict[str, Any] = {"name": "occupied", "type": "predicate", "probability": 0.9}
CHOICE: dict[str, Any] = {
    "name": "room",
    "type": "choice",
    "choice": "office",
    "confidence": 0.5,
    "probabilities": [
        {"value": "kitchen", "probability": 0.25},
        {"value": "office", "probability": 0.75},
    ],
}
SCORE: dict[str, Any] = {
    "name": "comfort",
    "type": "score",
    "score": 1.2,
    "confidence": 0.6,
    "probabilities": [
        {"label": "2", "probability": 0.3, "value": 2},
        {"label": "0", "probability": 0.1, "value": 0},
        {"label": "1", "probability": 0.6, "value": 1},
    ],
}


def _reply(*answers: dict[str, Any]) -> dict[str, Any]:
    return {"model": DECISION_MODEL, "answers": list(answers)}


async def _evaluate(
    hass: HomeAssistant, state: Any = None, **task: Any
) -> ai_task.EvaluationTaskResult:
    return await ai_task.async_evaluate(
        hass,
        task_name="Home",
        questions=task.pop("questions", QUESTIONS),
        state=state,
        entity_id=ENTITY,
        **task,
    )


async def test_entity(
    hass: HomeAssistant, gomodel: FakeGoModel, evaluate_entry: MockConfigEntry
) -> None:
    """The entity evaluates and takes attachments."""
    assert gomodel
    assert await setup_integration(hass, evaluate_entry)

    state = hass.states.get(ENTITY)

    assert state is not None
    assert state.attributes["supported_features"] == (
        ai_task.AITaskEntityFeature.EVALUATE | ai_task.AITaskEntityFeature.SUPPORT_ATTACHMENTS
    )


async def test_evaluate(
    hass: HomeAssistant, gomodel: FakeGoModel, evaluate_entry: MockConfigEntry
) -> None:
    """The questions go as typed questions about the state; the answers come back typed."""
    assert await setup_integration(hass, evaluate_entry)
    gomodel.decision_reply = _reply(PREDICATE, CHOICE, SCORE)

    result = await _evaluate(hass, {"lights": "on"})

    assert result.answers == {
        "occupied": ai_task.NoulAnswer(noul=0.9),
        "room": ai_task.ChoiceAnswer(
            choice="office", probabilities={"kitchen": 0.25, "office": 0.75}
        ),
        "comfort": ai_task.ScoreAnswer(score=1.2, probabilities=[0.1, 0.6, 0.3]),
    }
    (body,) = gomodel.bodies("/decisions")
    assert body["model"] == DECISION_MODEL
    assert json.loads(body["input"]) == {"lights": "on"}
    assert body["questions"] == [
        {"type": "predicate", "name": "occupied", "instructions": "Is someone home?"},
        {
            "type": "choice",
            "name": "room",
            "instructions": "Which room?",
            "choices": [
                {"value": "kitchen", "description": "Where food is made"},
                {"value": "office", "description": "Where work is done"},
            ],
        },
        {
            "type": "score",
            "name": "comfort",
            "instructions": "How comfortable is it?",
            "levels": [
                {"label": "0", "description": "Cold"},
                {"label": "1", "description": "Fine"},
                {"label": "2", "description": "Warm"},
            ],
        },
    ]


async def test_text_state(
    hass: HomeAssistant, gomodel: FakeGoModel, evaluate_entry: MockConfigEntry
) -> None:
    """A state that is text goes as it is."""
    assert await setup_integration(hass, evaluate_entry)
    gomodel.decision_reply = _reply(PREDICATE)

    await _evaluate(hass, "The lights are on.", questions={"occupied": QUESTIONS["occupied"]})

    assert gomodel.bodies("/decisions")[0]["input"] == "The lights are on."


@pytest.mark.parametrize("state", ["Evening.", None])
async def test_images(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    evaluate_entry: MockConfigEntry,
    tmp_path: Path,
    state: str | None,
) -> None:
    """Images go as data URLs in a user message, behind the state if there is one."""
    assert await setup_integration(hass, evaluate_entry)
    gomodel.decision_reply = _reply(PREDICATE)
    snapshot = tmp_path / "snapshot.jpg"
    snapshot.write_bytes(b"jpeg")
    media = media_source.PlayMedia(url="/snapshot.jpg", mime_type="image/jpg", path=snapshot)

    with patch("homeassistant.components.media_source.async_resolve_media", return_value=media):
        await _evaluate(
            hass,
            state,
            questions={"occupied": QUESTIONS["occupied"]},
            attachments=[{"media_content_id": "media-source://x/snapshot.jpg"}],
        )

    (message,) = gomodel.bodies("/decisions")[0]["input"]
    assert message["role"] == "user"
    assert len(message["content"]) == (1 if state is None else 2)
    assert message["content"][-1] == {
        "type": "input_image",
        "image_url": "data:image/jpeg;base64,anBlZw==",
    }


@pytest.mark.parametrize(
    "refused",
    [
        ("letter.pdf", "application/pdf", "unsupported_file_type"),
        ("gone.png", "image/png", "file_not_found"),
    ],
)
async def test_image_refused(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    evaluate_entry: MockConfigEntry,
    tmp_path: Path,
    refused: tuple[str, str, str],
) -> None:
    """Only images that are there go; anything else fails before GoModel is asked."""
    name, mime_type, key = refused
    assert await setup_integration(hass, evaluate_entry)
    if name.endswith(".pdf"):
        (tmp_path / name).write_bytes(b"pdf")
    media = media_source.PlayMedia(url=f"/{name}", mime_type=mime_type, path=tmp_path / name)

    with (
        patch("homeassistant.components.media_source.async_resolve_media", return_value=media),
        pytest.raises(HomeAssistantError) as raised,
    ):
        await _evaluate(hass, attachments=[{"media_content_id": f"media-source://x/{name}"}])

    assert raised.value.translation_key == key
    assert gomodel.bodies("/decisions") == []


@pytest.mark.parametrize(
    ("status", "key"), [(404, "decisions_unavailable"), (400, "request_failed")]
)
async def test_refused(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    evaluate_entry: MockConfigEntry,
    status: int,
    key: str,
) -> None:
    """No decisions in GoModel names what they need; any other refusal fails with its message."""
    assert await setup_integration(hass, evaluate_entry)
    gomodel.failures["/decisions"] = status

    with pytest.raises(HomeAssistantError) as raised:
        await _evaluate(hass, "State.")

    assert raised.value.translation_key == key


@pytest.mark.parametrize(
    ("answers", "key"),
    [
        ([{"name": "occupied", "type": "refusal", "refusal": "No."}], "refused_question"),
        ([{**PREDICATE, "name": "unknown"}], "unexpected_answer"),
        ([{**PREDICATE, "name": None}], "unexpected_answer"),
        ([PREDICATE, PREDICATE], "unexpected_answer"),
        ([{**CHOICE, "name": "occupied"}], "unexpected_answer"),
        ([PREDICATE], "unanswered_questions"),
        ([PREDICATE, {**CHOICE, "choice": "garage"}, SCORE], "unexpected_answer"),
        (
            [PREDICATE, {**CHOICE, "probabilities": CHOICE["probabilities"][:1]}, SCORE],
            "unexpected_answer",
        ),
        (
            [PREDICATE, CHOICE, {**SCORE, "probabilities": SCORE["probabilities"][:2]}],
            "unexpected_answer",
        ),
    ],
)
async def test_answers_that_do_not_fit(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    evaluate_entry: MockConfigEntry,
    answers: list[dict[str, Any]],
    key: str,
) -> None:
    """Answers that are refused, unknown, twice, missing or of the wrong kind fail."""
    assert await setup_integration(hass, evaluate_entry)
    gomodel.decision_reply = _reply(*answers)

    with pytest.raises(HomeAssistantError) as raised:
        await _evaluate(hass, "State.")

    assert raised.value.translation_key == key
