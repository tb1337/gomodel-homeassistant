# AI task

An AI task entity generates data with a chat model of GoModel: a text, or an answer in a
structure you define, also from images and PDFs. Automations and scripts use it through
**AI Task: Generate data** (`ai_task.generate_data`). An image generation entity generates
images with an image model ([Generating images](#generating-images)); an evaluation entity
answers typed questions with a decision model ([Evaluating](#evaluating)).

## Adding it

Open the GoModel entry under **Settings → Devices & services** and select **Add AI task**. Each
one is a subentry of the entry, with a device and an entity of its own.

| Parameter | Meaning |
| --- | --- |
| **Name** | The name of its device and entity, `GoModel AI Task` unless you type another |
| **Model** | A chat model of GoModel. The list shows the models whose metadata in GoModel names the mode `chat` or `responses`, and the models without a mode. For attachments, pick a model that reads images or PDFs |

The entity is named after the subentry, such as `ai_task.gomodel_ai_task`; pick it as
the default for generating data under **Settings → System → General → AI suggestions** if you
like.

## Generating data

The task's instructions go to GoModel's `POST /v1/chat/completions`; the answer is the task's
data. With a **structure**, the request asks for strict JSON of it (`response_format` of the type
`json_schema`, named after the task) and the data is the parsed answer. A field the structure
marks optional comes back as `null` when the model has nothing for it.

```yaml
action: ai_task.generate_data
data:
  entity_id: ai_task.gomodel_ai_task
  task_name: Front door
  instructions: Is there a parcel at the front door?
  structure:
    parcel:
      selector:
        boolean:
    description:
      selector:
        text:
  attachments:
    media_content_id: media-source://camera/camera.front_door
    media_content_type: image/jpeg
response_variable: result
```

**Attachments** go with the instructions: images as image URLs, PDFs as files, both inline as
base64. Other files are refused.

## When it fails

A task fails when GoModel refuses it or does not answer (as for the
[conversation agent](conversation.md#when-an-answer-fails)), when an attachment is no image or
PDF, when the answer to a structure is no JSON, or when GoModel returns no image.

## Generating images

An image generation entity generates images with an image model of GoModel, through **AI Task:
Generate image** (`ai_task.generate_image`). Add it with **Add image generation** on the entry;
its **Model** list shows the models whose metadata in GoModel names the mode
`image_generation`, and the models without a mode. Its name is `GoModel Image` unless you type
another, so the entity is `ai_task.gomodel_image`.

The task's instructions go as the prompt to GoModel's `POST /v1/images/generations`, for one
image. Home Assistant keeps the image in its media and returns where to find it, with the
format, the size and the prompt the model used where GoModel names them.

```yaml
action: ai_task.generate_image
data:
  entity_id: ai_task.gomodel_image
  task_name: Postcard
  instructions: A watercolor of a lighthouse at dawn.
response_variable: image
```

**Attachments** turn the task into an edit: the attached images (PNG, JPEG or WebP) go with the
instructions to GoModel's `POST /v1/images/edits`, such as to change a photo or to combine
several. Which models edit images, and how many at once, is up to their provider; GoModel names
a model that cannot in its error.

```yaml
action: ai_task.generate_image
data:
  entity_id: ai_task.gomodel_image
  task_name: Snow
  instructions: The same garden, covered in snow.
  attachments:
    media_content_id: media-source://camera/camera.garden
    media_content_type: image/jpeg
response_variable: image
```

## Evaluating

An evaluation entity answers typed questions about a state and images with a decision model of
GoModel, through **AI Task: Evaluate** (`ai_task.evaluate`): the probability of yes, a choice
among named options, or a score on ordered levels, each with its probabilities. Add it with
**Add evaluation** on the entry; its **Model** list shows the models whose id or name GoModel
lists marks them as decision models (`jev`, `kev`, `luna` or `decision` in it, such as TypeSafe's
Jev and Kev or OpenAI's `gpt-6-luna`), and you can type one that is missing. Where GoModel has no
provider of decisions, the flow stops and says so. Its name is `GoModel Evaluation` unless you
type another, so the entity is `ai_task.gomodel_evaluation`.

GoModel answers through `POST /v1/decisions` only with a provider of the type `openai`, `jev`,
`openrouter` or `azure` configured, and only with a model one of them serves for decisions.
Without one, a task fails with "GoModel answers no decisions with …".

The state goes as text (JSON for anything else); images (PNG, JPEG, WebP, GIF) go with it.
Which providers take images is up to GoModel: OpenRouter's decision models read text only.

```yaml
action: ai_task.evaluate
data:
  entity_id: ai_task.gomodel_evaluation
  task_name: Living room
  state: "{{ states.light | selectattr('state', 'eq', 'on') | map(attribute='name') | list }}"
  questions:
    occupied:
      type: noul
      instructions: Is someone in the living room?
    mood:
      type: choice
      instructions: Which light scene fits?
      criteria:
        bright: For reading or working
        dim: For watching a film
response_variable: answers
```

An evaluation fails when GoModel refuses it, when the model refuses or leaves out a question, or
when an answer does not fit its question.
