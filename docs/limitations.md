# Known limitations

- The conversation agent waits for the whole answer before Assist speaks it; it does not
  stream.
- GoModel names no languages or audio formats of a model: speech to text offers the languages
  of OpenAI's speech models and sends 16 kHz mono WAV; a model that takes less refuses the
  request.
- The lists of models offer what GoModel's metadata names; a model GoModel lists with a wrong
  mode is missing, one without a mode is offered everywhere.
- The address of an entry cannot be changed; remove the entry and add it again.
- GoModel is not found on the network by itself; its address has to be entered.
