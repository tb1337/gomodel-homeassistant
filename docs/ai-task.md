# AI task

An AI task entity generates data with a chat model of GoModel: a text, or an answer in a
structure you define, also from images and PDFs. Automations and scripts use it through
**AI Task: Generate data** (`ai_task.generate_data`). An image generation entity generates
images with an image model ([Generating images](#generating-images)).

## Adding it

Open the GoModel entry under **Settings → Devices & services** and select **Add AI task**. Each
one is a subentry of the entry, with a device and an entity of its own.

| Parameter | Meaning |
| --- | --- |
| **Model** | A chat model of GoModel. The list shows the models whose metadata in GoModel names the mode `chat` or `responses`, and the models without a mode. For attachments, pick a model that reads images or PDFs |

The entity is named after the model, such as `ai_task.example_provider_example_chat`; pick it as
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
  entity_id: ai_task.example_provider_example_chat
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
`image_generation`, and the models without a mode. It is named after the model, such as
`ai_task.example_provider_example_image`.

The task's instructions go as the prompt to GoModel's `POST /v1/images/generations`, for one
image. Home Assistant keeps the image in its media and returns where to find it, with the
format, the size and the prompt the model used where GoModel names them.

```yaml
action: ai_task.generate_image
data:
  entity_id: ai_task.example_provider_example_image
  task_name: Postcard
  instructions: A watercolor of a lighthouse at dawn.
response_variable: image
```

Images from attachments, such as changing a photo, are not supported yet.
