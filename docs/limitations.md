# Known limitations

- An AI task with a structure asks for strict JSON; a model or provider without structured
  outputs refuses the task or answers without the structure.
- Evaluation needs a provider of decisions in GoModel (`openai`, `jev`, `openrouter` or `azure`);
  GoModel's metadata names no mode for them, so the list shows every model.
- AI tasks take images and PDFs as attachments, nothing else; image generation takes none.
- The conversation agent waits for the whole answer before Assist speaks it; it does not
  stream.
- GoModel names no languages or audio formats of a model: speech to text and text to speech
  offer the languages of OpenAI's speech models, speech to text sends 16 kHz mono WAV and text
  to speech asks for MP3; a model that takes less refuses the request.
- Text to speech offers the voices GoModel lists when the entity starts; a voice added later
  shows after a reload.
- The lists of models offer what GoModel's metadata names; a model GoModel lists with a wrong
  mode is missing, one without a mode is offered everywhere.
- The address of an entry cannot be changed; remove the entry and add it again.
- GoModel is not found on the network by itself; its address has to be entered.
