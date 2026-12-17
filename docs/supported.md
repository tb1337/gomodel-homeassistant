# Supported functions

The integration works with a GoModel gateway that Home Assistant reaches and that takes the API
key. GoModel routes each request to the provider behind the model, so what works depends on the
providers you set up in GoModel.

| Entity | GoModel's endpoint | What the model needs |
| --- | --- | --- |
| [Conversation agent](conversation.md) | `POST /v1/chat/completions` | Chat; function calling for AI tools |
| [AI task](ai-task.md) | `POST /v1/chat/completions` | Chat; structured outputs for a structure; images or PDFs for attachments |
| [Image generation](ai-task.md#generating-images) | `POST /v1/images/generations`, `POST /v1/images/edits` | Image generation; image edits for attachments |
| [Evaluation](ai-task.md#evaluating) | `POST /v1/decisions` | A decision model of an `openai`, `jev`, `openrouter` or `azure` provider |
| [Speech to text](speech-to-text.md) | `POST /v1/audio/transcriptions` | Transcription of WAV |
| [Text to speech](text-to-speech.md) | `POST /v1/audio/speech`, `GET /v1/audio/voices` | Speech as MP3; a voice listing for the list of voices |

Every entry asks `GET /v1/models` to check GoModel and to fill the lists of models, sorted by the
modes GoModel's metadata names.

The integration needs no devices: each entity is a service on a device of its own, which the
subentry adds and removes.
