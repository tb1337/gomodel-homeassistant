# Conversation agent

A conversation agent answers in Assist with a chat model of GoModel. It can control Home
Assistant through the AI tools you give it.

## Adding an agent

Open the GoModel entry under **Settings → Devices & services** and select **Add conversation
agent**. Each agent is a subentry of the entry, with a device and an entity of its own; add as
many as you like, with different models or instructions.

| Parameter | Meaning |
| --- | --- |
| **Name** | The name of its device and entity, `GoModel Conversation` unless you type another |
| **Model** | A chat model of GoModel. The list shows the models whose metadata in GoModel names the mode `chat` or `responses`, and the models without a mode, such as most local ones; the name GoModel shows comes first, its id in brackets |
| **Instructions** | How the agent answers; a template. It starts with Home Assistant's recommended instructions |
| **AI tools** | What the agent may use and control in Home Assistant, such as **Assist**. Without one, the agent only talks |

The agent and its device are named after the subentry, such as
`conversation.gomodel_conversation`; rename them as you like. **Reconfigure** on the agent
changes its parameters and keeps its name.

Then pick the agent in **Settings → Voice assistants** for an assistant.

## How it answers

The agent sends the conversation to GoModel's `POST /v1/chat/completions`, with the instructions
and the AI tools as functions, and takes the answer as a stream: Assist shows the text, and
starts to speak it, while the model is still writing. When the model calls a tool, the agent runs it and sends the
result back, for at most 10 rounds of tool calls per answer. GoModel's own features, such as
virtual models, failover, budgets and the request log, apply as for any other client; the
conversation's id is sent as `user`.

## When an answer fails

- GoModel refuses the request, such as for a model the key may not use: the answer is an error
  with GoModel's message, and the agent stays available.
- GoModel does not answer, or the stream breaks off: the answer is an error, and the agent is unavailable until GoModel
  answers again. The integration asks every minute meanwhile.
- GoModel refuses the key: the answer is an error, and Home Assistant asks for a new key
  ([Setup](setup.md#a-new-key)).
