"""The AI task entities of the GoModel integration, one per subentry."""

from json import JSONDecodeError
from typing import TYPE_CHECKING, override

from homeassistant.components import ai_task, conversation
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.json import json_loads

from .const import DOMAIN
from .entity import GoModelChatEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import GoModelConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: GoModelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add an AI task entity for each subentry of AI task data."""
    for subentry in entry.get_subentries_of_type("ai_task_data"):
        async_add_entities(
            [GoModelAITaskDataEntity(entry, subentry)], config_subentry_id=subentry.subentry_id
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
