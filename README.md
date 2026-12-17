<img src="custom_components/gomodel/brand/icon.png" alt="GoModel" width="96" align="right">

# GoModel for Home Assistant

[![Marketplace: custom repository](https://img.shields.io/badge/Marketplace-custom%20repository-41BDF5.svg)](#installation)
[![Release](https://img.shields.io/github/v/release/tb1337/gomodel-homeassistant)](https://github.com/tb1337/gomodel-homeassistant/releases)
[![Quality scale: Platinum](https://img.shields.io/badge/quality%20scale-platinum-E5E4E2.svg)](https://developers.home-assistant.io/docs/core/integration-quality-scale/)
[![License: MIT](https://img.shields.io/github/license/tb1337/gomodel-homeassistant)](LICENSE)

Connects Home Assistant to [GoModel](https://github.com/ENTERPILOT/GOModel), the AI gateway that
offers the models of many providers behind one OpenAI-compatible API. The integration talks to
GoModel's API with the [openai](https://github.com/openai/openai-python) client.

> [!NOTE]
> The integration is new. It meets every rule of Home Assistant's
> [quality scale](https://developers.home-assistant.io/docs/core/integration-quality-scale/)
> up to Platinum.

## Features

- **Conversation agents** for Assist, with a chat model of GoModel, your instructions and AI
  tools to control Home Assistant
- **AI tasks** that generate data with a chat model of GoModel, also in a structure and from
  images and PDFs, images with an image model (also from attached images), and evaluations of typed questions with a
  decision model
- **Speech to text** for Assist, with a transcription model of GoModel and, if you like, a prompt
  and keywords
- **Text to speech** with a speech model of GoModel, in one of the voices GoModel lists for it

## Requirements

- Home Assistant 2026.11 or newer
- GoModel, reachable from Home Assistant
- An API key of GoModel: its master key or a key made in its dashboard

## Installation

<!-- ha-marketplace:exclude-start -->
[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=tb1337&repository=gomodel-homeassistant&category=integration)

> [!IMPORTANT]
> GoModel is not in the Marketplace's catalog: searching the Marketplace does not find it. Add
> this repository to your Marketplace as a custom repository first; the Marketplace asks you to
> connect GitHub for that.

1. In Home Assistant, go to **Settings → Marketplace** and select **Add from link**.
2. Under **GitHub link**, enter `tb1337/gomodel-homeassistant`, select the type **Integration** if
   asked, and select **Add**.
3. Open **GoModel** in the list, select **Install** and restart Home Assistant.

The Marketplace then offers new releases of the integration like those of any other.
<!-- ha-marketplace:exclude-end -->

## Configuration

Go to **Settings → Devices & services**, select **Add integration** and choose **GoModel**.

[![Open your Home Assistant instance and start setting up GoModel.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=gomodel)

| Parameter | Meaning |
| --- | --- |
| **URL** | The address of GoModel, such as `http://gomodel.example.com:8080`; `/v1` is added when it is missing |
| **API key** | GoModel's master key or a key made in its dashboard |

Then add the entities to the entry: **Add conversation agent** picks a model, the instructions and
the AI tools; **Add AI task** a chat model; **Add image generation** an image model; **Add evaluation** a decision model; **Add speech to text** a transcription model; **Add text to speech** a speech
model and its voice. Each takes a name for its device and entity, such as `GoModel Conversation`.

## Documentation

The full documentation is in [`docs/`](docs/README.md): [use cases](docs/use-cases.md),
[supported functions](docs/supported.md), [installation](docs/installation.md),
[setup](docs/setup.md), [conversation agent](docs/conversation.md), [AI task](docs/ai-task.md),
[speech to text](docs/speech-to-text.md), [text to speech](docs/text-to-speech.md),
[limitations](docs/limitations.md),
[troubleshooting](docs/troubleshooting.md), [removal](docs/removal.md).

## Development

Open the repository in its devcontainer (`.devcontainer/`); it runs `script/setup`, which
installs the dependencies and the Git hooks. Outside the devcontainer, `script/setup` creates a
local `.venv` first.

```sh
uv sync
uv run prek run --all-files   # every check: Ruff, mypy, pytest with coverage, typos, yamllint
script/develop                # Home Assistant with the integration on http://localhost:8123
```

How the code is built, tested and released: [DEVELOPMENT.md](DEVELOPMENT.md).

## License

MIT, see [LICENSE](LICENSE).
