# Speech to text

A speech-to-text entity turns what Assist hears into text with a transcription model of
GoModel.

## Adding it

Open the GoModel entry under **Settings → Devices & services** and select **Add speech to
text**. Each one is a subentry of the entry, with a device and an entity of its own.

| Parameter | Meaning |
| --- | --- |
| **Name** | The name of its device and entity, `GoModel STT` unless you type another |
| **Model** | A transcription model of GoModel. The list shows the models whose metadata in GoModel names the mode `audio_transcription`, and the models without a mode |
| **Own prompt and keywords** | Off by default. On, the two fields below go with each recording |
| **Prompt** | Text that guides the transcription, such as the spelling of names; a template |
| **Keywords** | Words the model should recognize, separated by commas; a template |

The entity is named after the subentry, such as `stt.gomodel_stt`. **Reconfigure** changes its
parameters and keeps its name; turning **Own prompt and keywords** off removes them.

Then pick the entity as **Speech-to-text** of an assistant in **Settings → Voice assistants**.

## How it transcribes

Assist records 16 kHz mono audio. The entity sends it as WAV to GoModel's
`POST /v1/audio/transcriptions`, with the model and the language of the assistant (`de` for
`de-DE`), and the prompt and keywords if set. The text GoModel returns is what Assist heard.

Whether a model takes the prompt and the keywords is up to its provider; one that does not may
ignore them or refuse the request.

## When it fails

A recording that fails returns no text, Assist reports it, and the log names the reason: a prompt
or keywords that do not render, or GoModel's error. When GoModel does not answer, the entity is
also unavailable until GoModel answers again.
