"""The base entities of the GoModel integration: one device per subentry, and the chat."""

import json
import logging
from typing import TYPE_CHECKING, Any, Literal

from homeassistant.components import conversation
from homeassistant.const import CONF_MODEL
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import llm
from homeassistant.helpers.json import json_dumps
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from openai import APIConnectionError, AuthenticationError, OpenAIError, PermissionDeniedError
from openai.types.chat import (
    ChatCompletionAssistantMessageParam,
    ChatCompletionFunctionToolParam,
    ChatCompletionMessage,
    ChatCompletionMessageFunctionToolCallParam,
    ChatCompletionMessageParam,
    ChatCompletionSystemMessageParam,
    ChatCompletionToolMessageParam,
    ChatCompletionUserMessageParam,
)
from openai.types.chat.chat_completion_message_function_tool_call_param import Function
from openai.types.shared_params import FunctionDefinition
from probatio import to_openapi

from .client import chat_completions
from .const import DOMAIN, MAX_TOOL_ITERATIONS
from .coordinator import GoModelCoordinator

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable

    from homeassistant.config_entries import ConfigSubentry

    from .coordinator import GoModelConfigEntry

_LOGGER = logging.getLogger(__name__)

# What the chat completions of most providers refuse in a tool's parameters.
UNSUPPORTED_SCHEMA_KEYS = frozenset({"oneOf", "anyOf", "allOf", "enum", "not"})


class GoModelEntity(CoordinatorEntity[GoModelCoordinator]):
    """An entity of a subentry: its own device, available while GoModel answers."""

    _attr_has_entity_name = True

    def __init__(self, entry: GoModelConfigEntry, subentry: ConfigSubentry) -> None:
        """Name the entity and its device after the subentry."""
        super().__init__(entry.runtime_data)
        self.subentry = subentry
        self.model: str = subentry.data[CONF_MODEL]
        self._attr_unique_id = subentry.subentry_id
        self._attr_device_info = dr.DeviceInfo(
            identifiers={(DOMAIN, subentry.subentry_id)},
            name=subentry.title,
            manufacturer="GoModel",
            model=self.model,
            entry_type=dr.DeviceEntryType.SERVICE,
        )

    async def _request[T](self, request: Awaitable[T]) -> T:
        """Await a request to GoModel and keep the coordinator's view of GoModel up to date."""
        try:
            result = await request
        except (AuthenticationError, PermissionDeniedError) as err:
            await self.coordinator.async_request_refresh()
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except APIConnectionError as err:
            self.coordinator.mark_connection_error()
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="cannot_connect"
            ) from err
        except OpenAIError as err:
            # GoModel answered, so the entity stays available.
            self.coordinator.async_set_updated_data(None)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="request_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self.coordinator.async_set_updated_data(None)
        return result


class GoModelChatEntity(GoModelEntity):
    """An entity that answers a chat log through GoModel's chat completions."""

    async def _async_handle_chat_log(self, chat_log: conversation.ChatLog) -> None:
        """Ask the model for an answer, and again after each round of tool calls."""
        tools: list[ChatCompletionFunctionToolParam] = []
        if chat_log.llm_api:
            tools = [
                _format_tool(tool, chat_log.llm_api.custom_serializer)
                for tool in chat_log.llm_api.tools
            ]
        messages = [
            message for content in chat_log.content if (message := _to_message(content)) is not None
        ]
        create = chat_completions(self.coordinator.client).create

        for _ in range(MAX_TOOL_ITERATIONS):
            if tools:
                result = await self._request(
                    create(
                        model=self.model,
                        messages=messages,
                        tools=tools,
                        user=chat_log.conversation_id,
                    )
                )
            else:
                result = await self._request(
                    create(model=self.model, messages=messages, user=chat_log.conversation_id)
                )
            if not result.choices:
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_answer")
            messages.extend(
                [
                    message
                    async for content in chat_log.async_add_delta_content_stream(
                        self.entity_id, _deltas(result.choices[0].message)
                    )
                    if (message := _to_message(content)) is not None
                ]
            )
            if not chat_log.unresponded_tool_results:
                return
        _LOGGER.warning(
            "Stopped after %s rounds of tool calls with tool calls left", MAX_TOOL_ITERATIONS
        )


def _format_tool(
    tool: llm.Tool, custom_serializer: Callable[[Any], Any] | None
) -> ChatCompletionFunctionToolParam:
    """Describe a tool of Home Assistant as a function of the chat completions."""
    schema = to_openapi(
        tool.parameters, custom_serializer=custom_serializer, openapi_version="3.1.0"
    )
    function = FunctionDefinition(
        name=tool.name,
        parameters={k: v for k, v in schema.items() if k not in UNSUPPORTED_SCHEMA_KEYS},
    )
    if tool.description:
        function["description"] = tool.description
    return ChatCompletionFunctionToolParam(type="function", function=function)


def _to_message(content: conversation.Content) -> ChatCompletionMessageParam | None:
    """Return a message of the chat completions for an entry of the chat log, if it has one."""
    if isinstance(content, conversation.ToolResultContent):
        return ChatCompletionToolMessageParam(
            role="tool",
            tool_call_id=content.tool_call_id,
            content=json_dumps({"data": content.result.data, "error": content.result.error}),
        )
    role: Literal["system", "user", "assistant"] = content.role
    if role == "system" and content.content:
        return ChatCompletionSystemMessageParam(role="system", content=content.content)
    if role == "user" and content.content:
        return ChatCompletionUserMessageParam(role="user", content=content.content)
    if role == "assistant":
        message = ChatCompletionAssistantMessageParam(role="assistant", content=content.content)
        if isinstance(content, conversation.AssistantContent) and content.tool_calls:
            message["tool_calls"] = [
                ChatCompletionMessageFunctionToolCallParam(
                    type="function",
                    id=tool_call.id,
                    function=Function(
                        name=tool_call.tool_name, arguments=json_dumps(tool_call.tool_args)
                    ),
                )
                for tool_call in content.tool_calls
            ]
        return message
    return None


async def _deltas(
    message: ChatCompletionMessage,
) -> AsyncGenerator[conversation.AssistantContentDeltaDict]:
    """Hand the model's message to the chat log, with its calls of tools."""
    delta: conversation.AssistantContentDeltaDict = {
        "role": message.role,
        "content": message.content,
    }
    if message.tool_calls:
        delta["tool_calls"] = [
            llm.ToolInput(
                id=tool_call.id,
                tool_name=tool_call.function.name,
                tool_args=_arguments(tool_call.function.arguments),
            )
            for tool_call in message.tool_calls
            if tool_call.type == "function"
        ]
    yield delta


def _arguments(arguments: str) -> Any:
    """Read the arguments of a tool call, which the model sends as JSON."""
    try:
        return json.loads(arguments)
    except json.JSONDecodeError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="invalid_tool_arguments"
        ) from err
