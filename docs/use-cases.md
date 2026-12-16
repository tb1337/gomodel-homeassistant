# Use cases and examples

What the integration's entities do together, with made-up entity ids; yours are named after the
models you pick.

## A voice assistant on your own gateway

Add a conversation agent, speech to text and text to speech, then build an assistant under
**Settings → Voice assistants** from the three. Every model runs through GoModel, so its
budgets, failover and request log cover the assistant, and switching a provider happens in
GoModel, not in Home Assistant.

## A morning summary

A chat model sums up the day and a speech model reads it out:

```yaml
triggers:
  - trigger: time
    at: "07:00:00"
actions:
  - action: ai_task.generate_data
    data:
      entity_id: ai_task.example_provider_example_chat
      task_name: Morning
      instructions: >-
        Write two short sentences for the morning. The weather today:
        {{ states('weather.home') }}, {{ state_attr('weather.home', 'temperature') }} °C.
    response_variable: summary
  - action: tts.speak
    target:
      entity_id: tts.example_provider_example_speech
    data:
      media_player_entity_id: media_player.kitchen
      message: "{{ summary.data }}"
```

## Reading a camera snapshot

A chat model that reads images answers in a structure an automation can test:

```yaml
actions:
  - action: ai_task.generate_data
    data:
      entity_id: ai_task.example_provider_example_chat
      task_name: Front door
      instructions: Is there a parcel at the front door?
      structure:
        parcel:
          selector:
            boolean:
      attachments:
        media_content_id: media-source://camera/camera.front_door
        media_content_type: image/jpeg
    response_variable: door
  - condition: template
    value_template: "{{ door.data.parcel }}"
  - action: notify.notify
    data:
      message: A parcel is waiting at the front door.
```

## Deciding with probabilities

An evaluation answers with probabilities instead of text, so an automation can act only when the
model is sure:

```yaml
actions:
  - action: ai_task.evaluate
    data:
      entity_id: ai_task.example_provider_example_decision
      task_name: Away
      state: >-
        {{ {'doors': states.binary_sensor | selectattr('state', 'eq', 'on')
            | map(attribute='name') | list, 'time': now().isoformat()} }}
      questions:
        everyone_away:
          type: noul
          instructions: Has everyone left the house?
    response_variable: away
  - condition: template
    value_template: "{{ away.answers.everyone_away.noul > 0.9 }}"
  - action: climate.set_preset_mode
    target:
      entity_id: climate.living_room
    data:
      preset_mode: away
```

## A picture for the dashboard

An image model draws a picture for a dashboard or a notification:

```yaml
actions:
  - action: ai_task.generate_image
    data:
      entity_id: ai_task.example_provider_example_image
      task_name: Season
      instructions: A calm watercolor of the garden in {{ now().strftime('%B') }}.
    response_variable: picture
  - action: notify.notify
    data:
      message: Today's picture
      data:
        image: "{{ picture.url }}"
```
