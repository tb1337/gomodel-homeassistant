"""The conversation agents of the GoModel integration, one per subentry."""

from typing import TYPE_CHECKING, Literal, override

from homeassistant.components import conversation
from homeassistant.const import CONF_LLM_HASS_API, CONF_PROMPT, MATCH_ALL

from .const import DOMAIN
from .entity import GoModelChatEntity

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigSubentry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import GoModelConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: GoModelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a conversation agent for each conversation subentry."""
    for subentry in entry.get_subentries_of_type("conversation"):
        async_add_entities(
            [GoModelConversationEntity(entry, subentry)], config_subentry_id=subentry.subentry_id
        )


class GoModelConversationEntity(GoModelChatEntity, conversation.ConversationEntity):
    """A conversation agent that answers with a model of GoModel."""

    _attr_name = None

    def __init__(self, entry: GoModelConfigEntry, subentry: ConfigSubentry) -> None:
        """Control Home Assistant when the subentry gives the agent AI tools."""
        super().__init__(entry, subentry)
        if subentry.data.get(CONF_LLM_HASS_API):
            self._attr_supported_features = conversation.ConversationEntityFeature.CONTROL

    @property
    @override
    def supported_languages(self) -> list[str] | Literal["*"]:
        """Return every language: the model decides which it speaks."""
        return MATCH_ALL

    @override
    async def _async_handle_message(
        self, user_input: conversation.ConversationInput, chat_log: conversation.ChatLog
    ) -> conversation.ConversationResult:
        """Give the chat log the prompt and the tools, and answer it."""
        options = self.subentry.data
        try:
            await chat_log.async_provide_llm_data(
                user_input.as_llm_context(DOMAIN),
                options.get(CONF_LLM_HASS_API),
                options.get(CONF_PROMPT),
                user_input.extra_system_prompt,
            )
        except conversation.ConverseError as err:
            return err.as_conversation_result()
        await self._async_handle_chat_log(chat_log)
        return conversation.async_get_result_from_chat_log(user_input, chat_log)
