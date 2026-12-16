# GoModel for Home Assistant

The integration connects Home Assistant to [GoModel](https://github.com/ENTERPILOT/GOModel), an
AI gateway that offers the models of many providers behind one OpenAI-compatible API. It talks to
GoModel's API with the [openai](https://github.com/openai/openai-python) client.

One entry sets up one GoModel gateway, with an API key of it. Its subentries add the entities that
use GoModel's models: conversation agents and speech to text for Assist.

- [Installation](installation.md)
- [Setup](setup.md): the API key, the parameters, a new key
- [Conversation agent](conversation.md): a model of GoModel answers in Assist
- [Speech to text](speech-to-text.md): a model of GoModel transcribes what Assist hears
- [Known limitations](limitations.md)
- [Troubleshooting](troubleshooting.md): setup errors, the debug log
- [Removal](removal.md)
