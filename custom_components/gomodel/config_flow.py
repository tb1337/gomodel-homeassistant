"""The config flow of the GoModel integration, and the flows of its subentries."""

import logging
from typing import TYPE_CHECKING, Any, override
from urllib.parse import urlsplit

import probatio
from homeassistant import data_entry_flow
from homeassistant.config_entries import (
    SOURCE_USER,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import (
    CONF_API_KEY,
    CONF_LLM_HASS_API,
    CONF_MODEL,
    CONF_NAME,
    CONF_PROMPT,
    CONF_URL,
)
from homeassistant.core import callback
from homeassistant.helpers import llm
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TemplateSelector,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from openai import BadRequestError, OpenAIError

from .client import (
    connect_error,
    create_client,
    decisions_available,
    list_models,
    list_voices,
    without_retries,
)
from .const import (
    CHAT_MODES,
    CONF_CUSTOM_PROMPT_KEYWORDS,
    CONF_STT_KEYWORDS,
    CONF_STT_PROMPT,
    CONF_VOICE,
    DECISION_MODEL_HINTS,
    DOMAIN,
    IMAGE_MODES,
    RECOMMENDED_CONVERSATION_OPTIONS,
    SPEECH_MODES,
    TRANSCRIPTION_MODES,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from homeassistant.helpers.field_visibility import FieldCondition
    from openai import AsyncOpenAI

    from .client import GoModelModel, GoModelVoice
    from .coordinator import GoModelConfigEntry

_LOGGER = logging.getLogger(__name__)

_KEY = {
    probatio.Required(probatio.Secret(CONF_API_KEY)): TextSelector(
        TextSelectorConfig(type=TextSelectorType.PASSWORD)
    )
}

USER_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
        **_KEY,
    }
)
KEY_SCHEMA = probatio.Schema(_KEY)
URL_SCHEMA = probatio.Schema(
    {probatio.Required(CONF_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL))}
)

PLACEHOLDERS = {"example_url": "http://gomodel.example.com:8080"}


class GoModelConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up one GoModel gateway with an API key."""

    VERSION = 1

    @classmethod
    @callback
    @override
    def async_get_supported_subentry_types(
        cls, config_entry: GoModelConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return the flows of the subentries, one per kind of entity."""
        return {
            "ai_task_data": AITaskDataFlow,
            "ai_task_evaluate": AITaskEvaluateFlow,
            "ai_task_image": AITaskImageFlow,
            "conversation": ConversationFlow,
            "stt": STTFlow,
            "tts": TTSFlow,
        }

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the address and the key, and check them against GoModel."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_URL] = _normalized(user_input[CONF_URL])
            user_input[CONF_API_KEY] = user_input[CONF_API_KEY].strip()
            self._async_abort_entries_match({CONF_URL: user_input[CONF_URL]})
            if not (errors := await self._check(user_input)):
                return self.async_create_entry(title=_host(user_input[CONF_URL]), data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
            description_placeholders=PLACEHOLDERS,
        )

    async def async_step_reauth(self, _entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Ask for a new key once GoModel refuses the entry's."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Check the new key against the entry's GoModel and keep it."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input[CONF_API_KEY].strip()
            if not (errors := await self._check({**entry.data, CONF_API_KEY: key})):
                return self._update(entry, {CONF_API_KEY: key})
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=KEY_SCHEMA,
            errors=errors,
            description_placeholders={"name": entry.title},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address; the key stays and has to work there too."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            url = _normalized(user_input[CONF_URL])
            if url != entry.data[CONF_URL]:
                self._async_abort_entries_match({CONF_URL: url})
            if not (errors := await self._check({**entry.data, CONF_URL: url})):
                # A title that still names the old host follows the address.
                renamed = entry.title != _host(entry.data[CONF_URL])
                return self._update(entry, {CONF_URL: url}, None if renamed else _host(url))
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(URL_SCHEMA, user_input or entry.data),
            errors=errors,
            description_placeholders={**PLACEHOLDERS, "name": entry.title},
        )

    def _update(
        self, entry: GoModelConfigEntry, updates: dict[str, Any], title: str | None = None
    ) -> ConfigFlowResult:
        """Keep the changed data, and a new title if there is one, and reload the entry once."""
        # The update listener reloads a loaded entry whose data changes; any other is reloaded
        # here.
        reload = updates.items() <= entry.data.items() or not entry.update_listeners
        result = self.async_update_and_abort(
            entry, title=title or entry.title, data_updates=updates
        )
        if reload:
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return result

    async def _check(self, data: Mapping[str, Any]) -> dict[str, str]:
        """Ask GoModel at ``data`` for its models and return the error to show, if any."""
        try:
            await list_models(without_retries(await create_client(self.hass, data)))
        except OpenAIError as err:
            return {"base": connect_error(err)}
        except Exception:
            _LOGGER.exception("Unexpected error while connecting")
            return {"base": "unknown"}
        return {}


class GoModelSubentryFlow(ConfigSubentryFlow):
    """Add or change a subentry: one entity with a model GoModel offers."""

    # The modes of the models the subentry offers; None offers every model.
    modes: frozenset[str] | None
    # The name a new subentry and its device get, unless the user types another.
    default_name: str

    def __init__(self) -> None:
        """Start without the models, which the form fetches."""
        self.models: list[GoModelModel] = []

    @property
    def _is_new(self) -> bool:
        return self.source == SOURCE_USER

    @property
    def _client(self) -> AsyncOpenAI:
        """Return the client of the loaded entry, asking once."""
        entry: GoModelConfigEntry = self._get_entry()
        return without_retries(entry.runtime_data.client)

    async def _fetch_models(self) -> str | None:
        """Fetch the models of the subentry's modes; return why it failed, if it did."""
        if self._get_entry().state is not ConfigEntryState.LOADED:
            return "entry_not_loaded"
        try:
            models = await list_models(self._client)
        except OpenAIError as err:
            return connect_error(err)
        except Exception:
            _LOGGER.exception("Unexpected error while fetching the models")
            return "unknown"
        self.models = [model for model in models if self._offers(model)]
        return None

    def _offers(self, model: GoModelModel) -> bool:
        """Whether the subentry offers a model: one of its modes, or none at all."""
        return self.modes is None or not model.modes or bool(model.modes & self.modes)

    def _name_field(self) -> dict[Any, Any]:
        """Ask a new subentry for its name; a changed one keeps it."""
        if not self._is_new:
            return {}
        return {probatio.Required(CONF_NAME, default=self.default_name): str}

    def _model_selector(self, *, custom_value: bool = False) -> SelectSelector:
        """Offer the fetched models by name, sorted."""
        return SelectSelector(
            SelectSelectorConfig(
                options=[
                    SelectOptionDict(
                        value=model.id,
                        label=model.id if model.name == model.id else f"{model.name} ({model.id})",
                    )
                    for model in self.models
                ],
                custom_value=custom_value,
                mode=SelectSelectorMode.DROPDOWN,
                sort=True,
            )
        )

    def _save(self, data: dict[str, Any]) -> SubentryFlowResult:
        """Create the subentry under its name, or change it and keep the name."""
        if self._is_new:
            name = str(data.pop(CONF_NAME, "")).strip() or self.default_name
            return self.async_create_entry(title=name, data=data)
        return self.async_update_and_abort(
            self._get_entry(), self._get_reconfigure_subentry(), data=data
        )


class ConversationFlow(GoModelSubentryFlow):
    """Add or change a conversation agent: a chat model, its prompt and its AI tools."""

    modes = CHAT_MODES
    default_name = "GoModel Conversation"

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Add a conversation agent, with the recommended prompt and tools."""
        return await self.async_step_init(user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change a conversation agent."""
        return await self.async_step_init(user_input)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Ask for the model, the prompt and the AI tools."""
        if user_input is not None:
            if not user_input.get(CONF_LLM_HASS_API):
                user_input.pop(CONF_LLM_HASS_API, None)
            return self._save(user_input)
        if reason := await self._fetch_models():
            return self.async_abort(reason=reason)
        options = (
            dict(RECOMMENDED_CONVERSATION_OPTIONS)
            if self._is_new
            else dict(self._get_reconfigure_subentry().data)
        )
        apis = [
            SelectOptionDict(value=api.id, label=api.name) for api in llm.async_get_apis(self.hass)
        ]
        # An API that is gone no longer comes picked.
        known = {api["value"] for api in apis}
        picked = [api for api in options.get(CONF_LLM_HASS_API, []) if api in known]
        schema = probatio.Schema(
            {
                **self._name_field(),
                probatio.Required(CONF_MODEL): self._model_selector(),
                probatio.Optional(CONF_PROMPT): TemplateSelector(),
                probatio.Optional(CONF_LLM_HASS_API): SelectSelector(
                    SelectSelectorConfig(options=apis, multiple=True, mode=SelectSelectorMode.LIST)
                ),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                schema, {**options, CONF_LLM_HASS_API: picked}
            ),
        )


class ModelOnlyFlow(GoModelSubentryFlow):
    """Add or change an entity that needs nothing but a model."""

    # Whether a model GoModel does not list may be typed.
    custom_model = False

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Add the entity."""
        return await self.async_step_init(user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change the entity."""
        return await self.async_step_init(user_input)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Ask for the model."""
        if user_input is not None:
            return self._save(user_input)
        if reason := await self._fetch_models():
            return self.async_abort(reason=reason)
        options = {} if self._is_new else dict(self._get_reconfigure_subentry().data)
        schema = probatio.Schema(
            {
                **self._name_field(),
                probatio.Required(CONF_MODEL): self._model_selector(custom_value=self.custom_model),
            }
        )
        return self.async_show_form(
            step_id="init", data_schema=self.add_suggested_values_to_schema(schema, options)
        )


class AITaskDataFlow(ModelOnlyFlow):
    """Add or change an AI task entity that generates data: a chat model."""

    modes = CHAT_MODES
    default_name = "GoModel AI Task"


class AITaskEvaluateFlow(ModelOnlyFlow):
    """Add or change an AI task entity that evaluates: a decision model.

    GoModel's metadata knows no mode of decisions: the flow offers the models whose name says
    they are one, and takes a typed one; without a provider of decisions it stops.
    """

    modes = None
    custom_model = True
    default_name = "GoModel Evaluation"

    @override
    async def _fetch_models(self) -> str | None:
        """Fetch the decision models; stop where GoModel answers no decisions."""
        if reason := await super()._fetch_models():
            return reason
        try:
            available = await decisions_available(self._client)
        except OpenAIError as err:
            return connect_error(err)
        return None if available else "no_decisions"

    @override
    def _offers(self, model: GoModelModel) -> bool:
        """Whether a model's id or name names a decision model."""
        names = f"{model.id} {model.name}".lower()
        return any(hint in names for hint in DECISION_MODEL_HINTS)


class AITaskImageFlow(ModelOnlyFlow):
    """Add or change an AI task entity that generates images: an image model."""

    modes = IMAGE_MODES
    default_name = "GoModel Image"


class STTFlow(GoModelSubentryFlow):
    """Add or change a speech-to-text entity: a transcription model, its prompt and keywords."""

    modes = TRANSCRIPTION_MODES
    default_name = "GoModel STT"

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Add a speech-to-text entity."""
        return await self.async_step_init(user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change a speech-to-text entity."""
        return await self.async_step_init(user_input)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Ask for the model and, if wanted, a prompt and keywords."""
        if user_input is not None:
            for field in (CONF_STT_PROMPT, CONF_STT_KEYWORDS):
                if not user_input.get(field):
                    user_input.pop(field, None)
            return self._save(user_input)
        if reason := await self._fetch_models():
            return self.async_abort(reason=reason)
        options = {} if self._is_new else dict(self._get_reconfigure_subentry().data)
        custom: FieldCondition = {"field": CONF_CUSTOM_PROMPT_KEYWORDS, "value": True}
        schema = probatio.Schema(
            {
                **self._name_field(),
                probatio.Required(CONF_MODEL): self._model_selector(),
                probatio.Required(
                    CONF_CUSTOM_PROMPT_KEYWORDS,
                    default=options.get(CONF_CUSTOM_PROMPT_KEYWORDS, False),
                ): bool,
                data_entry_flow.Optional(CONF_STT_PROMPT, visible=custom): TemplateSelector(),
                data_entry_flow.Optional(CONF_STT_KEYWORDS, visible=custom): TemplateSelector(),
            }
        )
        return self.async_show_form(
            step_id="init", data_schema=self.add_suggested_values_to_schema(schema, options)
        )


class TTSFlow(GoModelSubentryFlow):
    """Add or change a text-to-speech entity: a speech model, then one of its voices."""

    modes = SPEECH_MODES
    default_name = "GoModel TTS"

    def __init__(self) -> None:
        """Start without the model, which the first step asks for, and without its voices."""
        super().__init__()
        self.data: dict[str, Any] = {}
        self.voices: list[GoModelVoice] = []

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Add a text-to-speech entity."""
        return await self.async_step_init(user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change a text-to-speech entity."""
        return await self.async_step_init(user_input)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Ask for the model."""
        if user_input is not None:
            self.data = user_input
            return await self.async_step_voice()
        if reason := await self._fetch_models():
            return self.async_abort(reason=reason)
        options = {} if self._is_new else dict(self._get_reconfigure_subentry().data)
        schema = probatio.Schema(
            {**self._name_field(), probatio.Required(CONF_MODEL): self._model_selector()}
        )
        return self.async_show_form(
            step_id="init", data_schema=self.add_suggested_values_to_schema(schema, options)
        )

    async def async_step_voice(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask for a voice of the model; type one where GoModel lists none."""
        errors: dict[str, str] = {}
        if user_input is None:
            try:
                self.voices = await list_voices(self._client, self.data[CONF_MODEL])
            except BadRequestError:
                # The model's provider lists no voices.
                self.voices = []
            except OpenAIError as err:
                return self.async_abort(reason=connect_error(err))
        elif voice := user_input[CONF_VOICE].strip():
            return self._save({**self.data, CONF_VOICE: voice})
        else:
            errors[CONF_VOICE] = "voice_required"
        selector: SelectSelector | TextSelector = TextSelector()
        if self.voices:
            selector = SelectSelector(
                SelectSelectorConfig(
                    options=[
                        SelectOptionDict(
                            value=voice.id,
                            label=voice.id
                            if voice.name == voice.id
                            else f"{voice.name} ({voice.id})",
                        )
                        for voice in self.voices
                    ],
                    custom_value=True,
                    mode=SelectSelectorMode.DROPDOWN,
                )
            )
        suggested = {}
        if not self._is_new:
            current = self._get_reconfigure_subentry().data
            if current[CONF_MODEL] == self.data[CONF_MODEL]:
                suggested = {CONF_VOICE: current[CONF_VOICE]}
        return self.async_show_form(
            step_id="voice",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema({probatio.Required(CONF_VOICE): selector}), suggested
            ),
            errors=errors,
            description_placeholders={"model": self.data[CONF_MODEL]},
        )


def _host(url: str) -> str:
    """Name an entry by the host of its address, with its port and without credentials."""
    return urlsplit(url).netloc.rpartition("@")[2]


def _normalized(url: str) -> str:
    """Return an address as the client takes it: no blanks, ending in GoModel's ``/v1``."""
    url = url.strip().rstrip("/")
    return url if url.endswith("/v1") else f"{url}/v1"
