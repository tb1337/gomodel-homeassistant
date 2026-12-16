# GoModel for Home Assistant

The integration connects Home Assistant to [GoModel](https://github.com/ENTERPILOT/GOModel), an
AI gateway that offers the models of many providers behind one OpenAI-compatible API. It talks to
GoModel's API with the [openai](https://github.com/openai/openai-python) client.

One entry sets up one GoModel gateway, with an API key of it. For now the integration sets up and
checks the connection; the features that use GoModel's models come next.

- [Installation](installation.md)
- [Setup](setup.md): the API key, the parameters, a new key
- [Known limitations](limitations.md)
- [Troubleshooting](troubleshooting.md): setup errors, the debug log
- [Removal](removal.md)
