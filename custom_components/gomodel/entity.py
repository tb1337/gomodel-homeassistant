"""The base entities of the GoModel integration: one device per subentry, and the chat.

Also the attachments the chat and the AI tasks read.
"""

import base64
import json
import logging
from mimetypes import guess_file_type
from typing import TYPE_CHECKING, Any, Literal

import probatio
from homeassistant.components import conversation
from homeassistant.const import CONF_MODEL
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import llm
from homeassistant.helpers.json import json_dumps
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify
from openai import (
    APIConnectionError,
    AuthenticationError,
    Omit,
    OpenAIError,
    PermissionDeniedError,
    omit,
)
from openai.types.chat import (
    ChatCompletionAssistantMessageParam,
    ChatCompletionChunk,
    ChatCompletionContentPartParam,
    ChatCompletionFunctionToolParam,
    ChatCompletionMessageFunctionToolCallParam,
    ChatCompletionMessageParam,
    ChatCompletionSystemMessageParam,
    ChatCompletionToolMessageParam,
    ChatCompletionUserMessageParam,
)
from openai.types.chat.chat_completion_message_function_tool_call_param import Function
from openai.types.shared_params import FunctionDefinition, ResponseFormatJSONSchema

from .client import chat_completions
from .const import DOMAIN, MAX_TOOL_ITERATIONS
from .coordinator import GoModelCoordinator
from .schema import adjust_schema

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterable, Awaitable, Callable

    from homeassistant.config_entries import ConfigSubentry
    from openai.types.shared_params.response_format_json_schema import JSONSchema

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
        except OpenAIError as err:
            raise await self._failure(err) from err
        self.coordinator.async_set_updated_data(None)
        return result

    async def _stream[T](self, chunks: AsyncIterable[T]) -> AsyncGenerator[T]:
        """Pass a stream of GoModel on; a failure midway counts as one of the request."""
        try:
            async for chunk in chunks:
                yield chunk
        except OpenAIError as err:
            raise await self._failure(err) from err

    async def _failure(self, err: OpenAIError) -> HomeAssistantError:
        """Tell the coordinator what a failed request says about GoModel; return the error."""
        if isinstance(err, AuthenticationError | PermissionDeniedError):
            await self.coordinator.async_request_refresh()
            return HomeAssistantError(translation_domain=DOMAIN, translation_key="invalid_auth")
        if isinstance(err, APIConnectionError):
            self.coordinator.mark_connection_error(err)
            return HomeAssistantError(translation_domain=DOMAIN, translation_key="cannot_connect")
        # GoModel answered, so the entity stays available.
        self.coordinator.async_set_updated_data(None)
        return HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="request_failed",
            translation_placeholders={"error": str(err)},
        )


class GoModelChatEntity(GoModelEntity):
    """An entity that answers a chat log through GoModel's chat completions, streamed."""

    async def _async_handle_chat_log(
        self,
        chat_log: conversation.ChatLog,
        structure_name: str | None = None,
        structure: probatio.Schema | None = None,
    ) -> None:
        """Ask the model for an answer, and again after each round of tool calls.

        Args:
            chat_log: The conversation so far; the answer is added to it.
            structure_name: The name of the structure, such as the task's.
            structure: The structure the answer has to follow, as JSON.

        """
        tools: list[ChatCompletionFunctionToolParam] | Omit = omit
        if chat_log.llm_api:
            tools = [
                _format_tool(tool, chat_log.llm_api.custom_serializer)
                for tool in chat_log.llm_api.tools
            ]
        *history, last = chat_log.content
        messages = [message for content in history if (message := _to_message(content)) is not None]
        if isinstance(last, conversation.UserContent) and last.attachments:
            parts = await self.hass.async_add_executor_job(_file_parts, last.attachments)
            if last.content:
                parts.insert(0, {"type": "text", "text": last.content})
            messages.append(ChatCompletionUserMessageParam(role="user", content=parts))
        elif (message := _to_message(last)) is not None:
            messages.append(message)
        response_format: ResponseFormatJSONSchema | Omit = omit
        if structure:
            response_format = ResponseFormatJSONSchema(
                type="json_schema",
                json_schema=_structured_output(structure_name or "", structure, chat_log.llm_api),
            )
        create = chat_completions(self.coordinator.client).create

        for _ in range(MAX_TOOL_ITERATIONS):
            chunks = await self._request(
                create(
                    model=self.model,
                    messages=messages,
                    tools=tools,
                    response_format=response_format,
                    user=chat_log.conversation_id,
                    stream=True,
                )
            )
            messages.extend(
                [
                    message
                    async for content in chat_log.async_add_delta_content_stream(
                        self.entity_id, _deltas(self._stream(chunks))
                    )
                    if (message := _to_message(content)) is not None
                ]
            )
            if not chat_log.unresponded_tool_results:
                return
        _LOGGER.warning(
            "Stopped after %s rounds of tool calls with tool calls left", MAX_TOOL_ITERATIONS
        )


def _structured_output(
    name: str, structure: probatio.Schema, llm_api: llm.APIInstance | None
) -> JSONSchema:
    """Describe a structure as the strict JSON schema of a response format."""
    schema = probatio.to_openapi(
        structure,
        custom_serializer=llm_api.custom_serializer if llm_api else llm.selector_serializer,
        openapi_version="3.1.0",
    )
    adjust_schema(schema)
    return {"name": slugify(name)[:64] or "response", "strict": True, "schema": schema}


def read_attachment(
    attachment: conversation.Attachment, takes: Callable[[str], bool]
) -> tuple[str, bytes]:
    """Return an attachment's MIME type and bytes; run in the executor.

    Args:
        attachment: The file a task attaches.
        takes: Whether the task takes a MIME type; any other file is refused, and a missing one.

    """
    mime_type = attachment.mime_type or guess_file_type(attachment.path)[0] or ""
    mime_type = mime_type.partition(";")[0].strip().lower()
    if mime_type == "image/jpg":
        mime_type = "image/jpeg"
    if not takes(mime_type):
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


def data_url(mime_type: str, content: bytes) -> str:
    """Return a file inline: a data URL of its bytes in base64."""
    return f"data:{mime_type};base64,{base64.b64encode(content).decode()}"


def _chat_takes(mime_type: str) -> bool:
    """Whether the chat takes a file: an image or a PDF."""
    return mime_type.startswith("image/") or mime_type == "application/pdf"


def _file_parts(attachments: list[conversation.Attachment]) -> list[ChatCompletionContentPartParam]:
    """Read images and PDFs as parts of a message; run in the executor."""
    parts: list[ChatCompletionContentPartParam] = []
    for attachment in attachments:
        mime_type, content = read_attachment(attachment, _chat_takes)
        url = data_url(mime_type, content)
        if mime_type == "application/pdf":
            parts.append(
                {"type": "file", "file": {"filename": attachment.path.name, "file_data": url}}
            )
        else:
            parts.append({"type": "image_url", "image_url": {"url": url}})
    return parts


def _format_tool(
    tool: llm.Tool, custom_serializer: Callable[[Any], Any] | None
) -> ChatCompletionFunctionToolParam:
    """Describe a tool of Home Assistant as a function of the chat completions."""
    schema = probatio.to_openapi(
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
    chunks: AsyncIterable[ChatCompletionChunk],
) -> AsyncGenerator[conversation.AssistantContentDeltaDict]:
    """Hand the model's streamed message to the chat log as it comes, with its calls of tools.

    The pieces of a tool call come by the call's index; the calls go on once the model finishes
    them, or once the stream ends.
    """
    answered = False
    role_given = False
    calls: dict[int, dict[str, str]] = {}
    async for chunk in chunks:
        if not chunk.choices:
            continue
        answered = True
        choice = chunk.choices[0]
        delta: conversation.AssistantContentDeltaDict = {}
        if not role_given:
            role_given = True
            delta["role"] = "assistant"
        if choice.delta.content:
            delta["content"] = choice.delta.content
        for piece in choice.delta.tool_calls or []:
            call = calls.setdefault(piece.index, {"id": "", "name": "", "arguments": ""})
            if piece.id:
                call["id"] = piece.id
            if piece.function and piece.function.name:
                call["name"] = piece.function.name
            if piece.function and piece.function.arguments:
                call["arguments"] += piece.function.arguments
        if choice.finish_reason and calls:
            delta["tool_calls"] = _tool_calls(calls)
        if delta:
            yield delta
    if not answered:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_answer")
    if calls:
        yield {"tool_calls": _tool_calls(calls)}


def _tool_calls(calls: dict[int, dict[str, str]]) -> list[llm.ToolInput]:
    """Return the collected calls of tools in their order, and forget them."""
    inputs = [
        llm.ToolInput(
            id=call["id"],
            tool_name=call["name"],
            tool_args=_arguments(call["arguments"]) if call["arguments"] else {},
        )
        for _, call in sorted(calls.items())
    ]
    calls.clear()
    return inputs


def _arguments(arguments: str) -> Any:
    """Read the arguments of a tool call, which the model sends as JSON."""
    try:
        return json.loads(arguments)
    except json.JSONDecodeError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="invalid_tool_arguments"
        ) from err
