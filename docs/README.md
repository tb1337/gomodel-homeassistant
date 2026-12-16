# GoModel for Home Assistant

The integration connects Home Assistant to [GoModel](https://github.com/ENTERPILOT/GOModel), an
AI gateway that offers the models of many providers behind one OpenAI-compatible API. It talks to
GoModel's API with the [openai](https://github.com/openai/openai-python) client.

One entry sets up one GoModel gateway, with an API key of it. Its subentries add the entities that
use GoModel's models: conversation agents, speech to text and text to speech for Assist, and AI
tasks that generate data or images or evaluate.

- [Use cases and examples](use-cases.md): a voice assistant, summaries, snapshots, decisions,
  pictures
- [Supported functions](supported.md): what each entity needs of GoModel and its providers
- [Installation](installation.md)
- [Setup](setup.md): the API key, the parameters, a new key or address
- [Conversation agent](conversation.md): a model of GoModel answers in Assist
- [AI task](ai-task.md): a model of GoModel generates data, in a structure and from attachments,
  generates images, or evaluates typed questions
- [Speech to text](speech-to-text.md): a model of GoModel transcribes what Assist hears
- [Text to speech](text-to-speech.md): a model of GoModel speaks, in a voice it lists
- [Known limitations](limitations.md)
- [Troubleshooting](troubleshooting.md): setup errors, the diagnostics, the debug log
- [Removal](removal.md)
