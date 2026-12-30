# Text to speech

A text-to-speech entity speaks Assist's answers, and whatever automations send it, with a speech
model of GoModel.

## Adding it

Open the GoModel entry under **Settings → Devices & services** and select **Add text to
speech**. Each one is a subentry of the entry, with a device and an entity of its own.

1. **Name** and **Model**: the name of its device and entity, `GoModel TTS` unless you type
   another, and a speech model of GoModel. The list shows the models whose metadata in GoModel
   names the mode `audio_speech`, and the models without a mode.
2. **Voice**: the voice it speaks with unless Assist or an action picks another. The list shows
   the voices GoModel lists for the model (`GET /v1/audio/voices?model=`); type the id of
   another one if you like. Where GoModel lists no voices for the model's provider, such as for
   a hosted OpenAI-compatible API, type the id of a voice the provider knows. The voice cannot
   stay empty.

The entity is named after the subentry, such as `tts.gomodel_tts`. **Reconfigure** changes the
model and the voice and keeps its name.

Then pick the entity as **Text-to-speech** of an assistant in **Settings → Voice assistants**;
its voices are offered there too.

## How it speaks

The entity sends the text to GoModel's `POST /v1/audio/speech` with the model and the voice and
gets MP3 back. GoModel's speech takes no language: the model reads the text as it is. Home
Assistant keeps spoken texts in its cache of text to speech, per model and voice.

An action can pick another voice with the option `voice`:

```yaml
action: tts.speak
target:
  entity_id: tts.gomodel_tts
data:
  media_player_entity_id: media_player.kitchen
  message: The washing machine is done.
  options:
    voice: example-voice
```

## When it fails

A text GoModel refuses, such as for an unknown voice, fails with GoModel's message. When GoModel
does not answer, the entity is also unavailable until GoModel answers again.
