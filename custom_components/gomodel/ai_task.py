"""The AI task entities of the GoModel integration, one per subentry."""

import base64
import binascii
from json import JSONDecodeError
from typing import TYPE_CHECKING, override

from homeassistant.components import ai_task, conversation
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.json import json_loads

from .client import images
from .const import DOMAIN
from .entity import GoModelChatEntity, GoModelEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import GoModelConfigEntry

PARALLEL_UPDATES = 0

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
    """Add an AI task entity for each subentry of AI task data or images."""
    for subentry in entry.get_subentries_of_type("ai_task_data"):
        async_add_entities(
            [GoModelAITaskDataEntity(entry, subentry)], config_subentry_id=subentry.subentry_id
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
    """Generate images with an image model of GoModel, from the instructions."""

    _attr_name = None
    _attr_supported_features = ai_task.AITaskEntityFeature.GENERATE_IMAGE

    @override
    async def _async_generate_image(
        self, task: ai_task.GenImageTask, chat_log: conversation.ChatLog
    ) -> ai_task.GenImageTaskResult:
        """Generate one image from the instructions."""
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
