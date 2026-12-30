# Troubleshooting

## Setting up fails

| Message | What to do |
| --- | --- |
| **Failed to connect to GoModel** | Check the address: Home Assistant has to reach it, and GoModel has to answer `GET /v1/models` there. |
| **GoModel does not accept the API key** | Check the key in GoModel's dashboard: it may be deactivated, expired or lack access to the models. |
| **Unexpected error** | Look at the debug log below. |

## An entry that does not set up

Under **Settings → Devices & services**, the entry shows why it did not set up. When GoModel does
not answer, the entry tries again by itself. When GoModel refuses the key, enter a new one
([Setup](setup.md#a-new-key)).

## An agent's list of models is empty or misses a model

The list shows the models GoModel lists for the key (`GET /v1/models`) whose metadata names a
fitting mode, and those without a mode. Check the key's model access in GoModel's dashboard, and
the model's metadata on its **Models** page.

## The diagnostics

**Download diagnostics** in the entry's menu saves a file for a problem report: the entry's
subentries with their types, models and options, and whether GoModel answers. The API key, the
address, prompts and keywords are left out.

## The debug log

Turn on debug logging under **Settings → Devices & services → GoModel → Enable debug logging**,
reproduce the problem, then turn it off again; Home Assistant offers the log as a download. Or
in `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.gomodel: debug
    openai: debug
```

When GoModel stops answering, the log says so once ("… does not answer"), and once more when it
answers again.

The log can hold the address of GoModel and the names of its models; remove what you do not want
to share before you post it.
