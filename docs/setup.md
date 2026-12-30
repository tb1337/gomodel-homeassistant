# Setup

## The API key

Home Assistant uses an API key of GoModel: its master key (`GOMODEL_MASTER_KEY`) or, better, a
key made for Home Assistant alone in GoModel's dashboard. The integration sends it as a bearer
token, as every OpenAI client does.

## Adding the integration

Go to **Settings → Devices & services**, select **Add integration** and choose **GoModel**.

| Parameter | Meaning |
| --- | --- |
| **URL** | The address of GoModel, such as `http://gomodel.example.com:8080`; `/v1` is added when it is missing |
| **API key** | The key from above |

Before it saves the entry, the integration asks GoModel for its models (`GET /v1/models`): GoModel
has to answer and take the key. Each address can be set up once.

The entry is named after the host of the address, such as `gomodel.example.com:8080`; rename it
as you like.

## A new address

**Reconfigure** on the entry changes the address. The key stays and has to work at the new address
too; an address another entry has is refused. An entry still named after its old host is named
after the new one; a name you gave it stays.

## When the integration asks GoModel

The integration asks GoModel for its models (`GET /v1/models`) whenever the entry sets up: when
it is added, when Home Assistant starts and when the entry is reloaded. If GoModel does not
answer, the entry tries again by itself.

While the entry has entities, it asks again every hour, and every minute while GoModel does not
answer; meanwhile the entities are unavailable. A request of an entity that GoModel does not
answer counts the same.

## The entities

The entry itself has no entities: each subentry adds one, with its own device and model. Open the
entry under **Settings → Devices & services** and add them there:

- [Conversation agent](conversation.md)
- [AI task](ai-task.md), also for images
- [Speech to text](speech-to-text.md)
- [Text to speech](text-to-speech.md)

## A new key

When GoModel refuses the key, Home Assistant asks for a new one: it reports "Authentication
expired for gomodel.example.com:8080" (the entry's name) under **Settings → System → Repairs**,
and the entry under **Settings → Devices & services** offers to enter a new key. The address
stays.
