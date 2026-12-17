"""The AI task entities of the GoModel integration, one per subentry."""

import base64
import binascii
from json import JSONDecodeError
from typing import TYPE_CHECKING, override

from homeassistant.components import ai_task, conversation
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.json import json_dumps
from homeassistant.util.json import json_loads
from openai import NotFoundError

from .client import decisions, images
from .const import DOMAIN
from .entity import GoModelChatEntity, GoModelEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
    from openai.types.decision import Answer
    from openai.types.decision_create_params import Question
    from openai.types.decision_input_message_param import DecisionInputMessageParam
    from openai.types.decision_input_part_union_param import DecisionInputPartUnionParam

    from .coordinator import GoModelConfigEntry

PARALLEL_UPDATES = 0

# The images a decision takes, and those an image model edits.
DECISION_IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})
EDIT_IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})

# The MIME types of the image formats GoModel's images come in, by their first bytes.
IMAGE_SIGNATURES = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
    b"GIF8": "image/gif",
}


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: GoModelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add an AI task entity for each subentry of AI task data, evaluation or images."""
    for subentry in entry.get_subentries_of_type("ai_task_data"):
        async_add_entities(
            [GoModelAITaskDataEntity(entry, subentry)], config_subentry_id=subentry.subentry_id
        )
    for subentry in entry.get_subentries_of_type("ai_task_evaluate"):
        async_add_entities(
            [GoModelAITaskEvaluateEntity(entry, subentry)],
            config_subentry_id=subentry.subentry_id,
        )
    for subentry in entry.get_subentries_of_type("ai_task_image"):
        async_add_entities(
            [GoModelAITaskImageEntity(entry, subentry)], config_subentry_id=subentry.subentry_id
        )


class GoModelAITaskDataEntity(GoModelChatEntity, ai_task.AITaskEntity):
    """Generate data with a chat model of GoModel, as text or in a structure, from attachments."""

    _attr_name = None
    _attr_supported_features = (
        ai_task.AITaskEntityFeature.GENERATE_DATA | ai_task.AITaskEntityFeature.SUPPORT_ATTACHMENTS
    )

    @override
    async def _async_generate_data(
        self, task: ai_task.GenDataTask, chat_log: conversation.ChatLog
    ) -> ai_task.GenDataTaskResult:
        """Answer the task; a task with a structure gets its answer as JSON."""
        await self._async_handle_chat_log(chat_log, task.name, task.structure)
        answer = chat_log.content[-1]
        if not isinstance(answer, conversation.AssistantContent):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_answer")
        text = answer.content or ""
        if not task.structure:
            return ai_task.GenDataTaskResult(conversation_id=chat_log.conversation_id, data=text)
        try:
            data = json_loads(text)
        except JSONDecodeError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="answer_no_json"
            ) from err
        return ai_task.GenDataTaskResult(conversation_id=chat_log.conversation_id, data=data)


class GoModelAITaskImageEntity(GoModelEntity, ai_task.AITaskEntity):
    """Generate images with an image model of GoModel, or edit the attached ones."""

    _attr_name = None
    _attr_supported_features = (
        ai_task.AITaskEntityFeature.GENERATE_IMAGE | ai_task.AITaskEntityFeature.SUPPORT_ATTACHMENTS
    )

    @override
    async def _async_generate_image(
        self, task: ai_task.GenImageTask, chat_log: conversation.ChatLog
    ) -> ai_task.GenImageTaskResult:
        """Generate one image from the instructions, or from the attached images."""
        if task.attachments:
            files = await self.hass.async_add_executor_job(_image_files, task.attachments)
            response = await self._request(
                images(self.coordinator.client).edit(
                    model=self.model,
                    image=files[0] if len(files) == 1 else files,
                    prompt=task.instructions,
                    n=1,
                )
            )
        else:
            response = await self._request(
                images(self.coordinator.client).generate(
                    model=self.model, prompt=task.instructions, n=1
                )
            )
        image = response.data[0] if response.data else None
        if image is None or not image.b64_json:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_image")
        try:
            data = base64.b64decode(image.b64_json, validate=True)
        except binascii.Error as err:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_image") from err
        width, height = _size(response.size)
        return ai_task.GenImageTaskResult(
            image_data=data,
            conversation_id=chat_log.conversation_id,
            mime_type=_mime_type(data, response.output_format),
            width=width,
            height=height,
            model=self.model,
            revised_prompt=image.revised_prompt,
        )


class GoModelAITaskEvaluateEntity(GoModelEntity, ai_task.AITaskEntity):
    """Answer questions about a state and images with a decision model of GoModel."""

    _attr_name = None
    _attr_supported_features = (
        ai_task.AITaskEntityFeature.EVALUATE | ai_task.AITaskEntityFeature.SUPPORT_ATTACHMENTS
    )

    @override
    async def _async_evaluate(self, task: ai_task.EvaluationTask) -> ai_task.EvaluationTaskResult:
        """Ask GoModel's decisions the task's questions about its state and images."""
        state = task.state if isinstance(task.state, str) else json_dumps(task.state)
        decision_input: str | list[DecisionInputMessageParam] = state
        if task.attachments:
            content: list[DecisionInputPartUnionParam] = []
            if task.state is not None:
                content.append({"type": "input_text", "text": state})
            content.extend(await self.hass.async_add_executor_job(_images, task.attachments))
            decision_input = [{"role": "user", "content": content}]
        try:
            response = await self._request(
                decisions(self.coordinator.client).create(
                    model=self.model,
                    input=decision_input,
                    questions=[
                        _question(name, question) for name, question in task.questions.items()
                    ],
                )
            )
        except HomeAssistantError as err:
            if isinstance(err.__cause__, NotFoundError):
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="decisions_unavailable",
                    translation_placeholders={"model": self.model},
                ) from err.__cause__
            raise
        answers: dict[str, ai_task.EvaluationAnswer] = {}
        for answer in response.answers:
            name = answer.name
            if name is None or name not in task.questions or name in answers:
                raise _unexpected(name or "-")
            answers[name] = _answer(name, task.questions[name], answer)
        if missing := task.questions.keys() - answers.keys():
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="unanswered_questions",
                translation_placeholders={"questions": ", ".join(sorted(missing))},
            )
        return ai_task.EvaluationTaskResult(answers=answers)


def _question(name: str, question: ai_task.EvaluationQuestion) -> Question:
    """Ask a question of Home Assistant as a question of the decisions."""
    if question["type"] == "noul":
        return {"type": "predicate", "name": name, "instructions": question["instructions"]}
    if question["type"] == "choice":
        return {
            "type": "choice",
            "name": name,
            "instructions": question["instructions"],
            "choices": [
                {"value": value, "description": description}
                for value, description in question["criteria"].items()
            ],
        }
    return {
        "type": "score",
        "name": name,
        "instructions": question["instructions"],
        "levels": [
            {"label": str(index), "description": description}
            for index, description in enumerate(question["criteria"])
        ],
    }


def _answer(
    name: str, question: ai_task.EvaluationQuestion, answer: Answer
) -> ai_task.EvaluationAnswer:
    """Read an answer of the decisions as one of Home Assistant, checked against the question."""
    if answer.type == "refusal":
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="refused_question",
            translation_placeholders={"question": name},
        )
    if question["type"] == "noul" and answer.type == "predicate":
        return ai_task.NoulAnswer(noul=answer.probability)
    if question["type"] == "choice" and answer.type == "choice":
        probabilities = {
            option.value: option.probability
            for option in answer.probabilities
            if isinstance(option.value, str)
        }
        if (
            not isinstance(answer.choice, str)
            or answer.choice not in question["criteria"]
            or len(probabilities) != len(answer.probabilities)
            or probabilities.keys() != question["criteria"].keys()
        ):
            raise _unexpected(name)
        return ai_task.ChoiceAnswer(choice=answer.choice, probabilities=probabilities)
    if question["type"] == "score" and answer.type == "score":
        levels = sorted(answer.probabilities, key=lambda level: level.value)
        if [level.value for level in levels] != list(range(len(question["criteria"]))):
            raise _unexpected(name)
        return ai_task.ScoreAnswer(
            score=answer.score, probabilities=[level.probability for level in levels]
        )
    raise _unexpected(name)


def _unexpected(question: str) -> HomeAssistantError:
    """Return the error of an answer that does not fit the questions."""
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="unexpected_answer",
        translation_placeholders={"question": question},
    )


def _images(attachments: list[conversation.Attachment]) -> list[DecisionInputPartUnionParam]:
    """Read the attached images as parts of the decision's input; run in the executor."""
    parts: list[DecisionInputPartUnionParam] = []
    for attachment in attachments:
        mime_type, data = _read_image(attachment, DECISION_IMAGE_TYPES)
        encoded = base64.b64encode(data).decode()
        parts.append({"type": "input_image", "image_url": f"data:{mime_type};base64,{encoded}"})
    return parts


def _image_files(attachments: list[conversation.Attachment]) -> list[tuple[str, bytes, str]]:
    """Read the attached images as files to upload for an edit; run in the executor."""
    files: list[tuple[str, bytes, str]] = []
    for attachment in attachments:
        mime_type, data = _read_image(attachment, EDIT_IMAGE_TYPES)
        files.append((attachment.path.name, data, mime_type))
    return files


def _read_image(attachment: conversation.Attachment, types: frozenset[str]) -> tuple[str, bytes]:
    """Return an attached image's MIME type and bytes; refuse other files and missing ones."""
    mime_type = attachment.mime_type.partition(";")[0].strip().lower()
    if mime_type == "image/jpg":
        mime_type = "image/jpeg"
    if mime_type not in types:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="unsupported_file_type",
            translation_placeholders={"file_path": str(attachment.path)},
        )
    try:
        return mime_type, attachment.path.read_bytes()
    except OSError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="file_not_found",
            translation_placeholders={"file_path": str(attachment.path)},
        ) from err


def _mime_type(data: bytes, output_format: str | None) -> str:
    """Return the MIME type of an image: the format GoModel names, else its first bytes."""
    if output_format:
        return f"image/{output_format}"
    if data[8:12] == b"WEBP":
        return "image/webp"
    return next(
        (mime for signature, mime in IMAGE_SIGNATURES.items() if data.startswith(signature)),
        "image/png",
    )


def _size(size: str | None) -> tuple[int | None, int | None]:
    """Read ``1024x768`` as width and height; nothing for ``auto`` or none."""
    width, _, height = (size or "").partition("x")
    if width.isdecimal() and height.isdecimal():
        return int(width), int(height)
    return None, None
