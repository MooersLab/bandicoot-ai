# AI panels and the Emacs bridge

Bandicoot can show two AI windows, a **chatbot** and an **agent**, and can take
commands from Emacs. All three are provided by the Python package
`bandicoot_ai`, which uses the standard library only.

Bandicoot has no Python GUI toolkit, so the windows are pages in your web
browser. They are served by a small web server that runs inside Bandicoot and
listens on 127.0.0.1 only.

## Starting

| How | What happens |
| --- | --- |
| `bcoot-ai` | Bandicoot starts with the server on and the home page opens |
| Calculate -> AI Assistant -> Chatbot / Agent / Model Wiring | The same, in a Bandicoot built from source with `patches/native-menu.patch` |
| `open_ai_chat()`, `open_ai_agent()`, `open_ai_wiring()` in the Python console | The same |
| `start_ai_panels()` / `stop_ai_panels()` | Start or stop the server without opening a page |
| `BANDICOOT_AI=1 bcoot` | The server starts with Bandicoot |

Nothing listens unless one of these is used, or "Start with Bandicoot" is
ticked on the wiring page.

## Wiring the models

The **Wiring** page chooses which back end powers the chatbot and which powers
the agent. Each back end has a "List models" and a "Test" button.

| Back end | What it needs |
| --- | --- |
| Ollama | A running Ollama server (default `http://127.0.0.1:11434`) and a pulled model |
| Claude Code | The `claude` command; it is run as `claude -p` in an empty folder |
| Anthropic API | An API key, or the `ANTHROPIC_API_KEY` environment variable |
| OpenAI API | An API key, or `OPENAI_API_KEY` |
| Google Gemini API | An API key, or `GEMINI_API_KEY` (OpenAI-compatible endpoint) |
| Custom | The address of any OpenAI-compatible server, for example LM Studio |

Settings are stored in `~/.bandicoot-ai/config.json` with mode 0600. API keys
are never sent back to the browser.

## The chatbot

Ask questions about model building and Coot scripting. When the box "send
Bandicoot state" is ticked, the list of loaded molecules, the view centre, and
the active residue go along with each message. Python and Scheme blocks in a
reply have a "Run in Bandicoot" button.

## The agent

Give the agent a task. It works in steps: it writes a block of Python, the
block runs inside Bandicoot, and the output goes back to the model. It stops
when it answers without a block or reaches the step limit.

Approvals have three settings, on the agent page and on the wiring page:

- **ask before changes** (default): commands that only read or change the view
  run at once. Anything else, including refinement, mutation, deletion, saving,
  imports, and file access, waits for you to press "Approve and run".
- **ask before every command**
- **off**: every command runs without asking. Coot's backups remain the safety
  net.

The check that sorts commands is deliberately cautious: a call is run without
asking only when its name matches a list of read-only and view patterns.

Before a block runs, every function it calls is checked against the functions
that exist in your Bandicoot. A block that calls an invented function is not
run. The agent is told which names are missing and tries again.

### Knowing when the agent is finished

- The status bar at the bottom of the Bandicoot window shows "AI agent
  working, step N", what it is waiting for, and the elapsed time. It
  refreshes every 3 seconds and ends with "AI agent: finished".
- A banner above the message box pulses while the agent works, turns red
  while it waits for your approval, and turns green when the run is over.
- The browser tab title reads "(working)", "(needs approval)", or "(done)".

## Attaching images

Both windows accept up to four images per message. Paste a screenshot into
the message box, press "Attach image", drop files on the bottom panel, or
press "Snapshot of Bandicoot view" to capture the graphics view directly.

| Back end | How images are passed | Note |
| --- | --- | --- |
| Claude Code | Written to its temporary folder; it is told to open them | |
| Anthropic, OpenAI, Gemini, custom | Sent inline with the message | The model must accept images |
| Ollama | Sent inline with the message | Needs a vision model |

## The Emacs bridge and Scheme

The same server accepts code from Emacs (see the `bandi-coot` Emacs package).
Bandicoot has no Guile, so Scheme is evaluated by a small interpreter
(`bandicoot_ai/scheme.py`) that maps each procedure onto the matching Python
function: `(valid-model-molecule? 0)` calls `valid_model_molecule_qm(0)`. Try it
in the Python console with `coot_scheme("(molecule-name 0)")`.

The bridge answers `POST /api/eval` with a JSON object that holds `ok`,
`value`, `repr`, `output`, and `error`. The `lang` field of the request is
`scheme` or `python`.

Clients find the server through `~/.bandicoot-ai/bridge.json` (mode 0600),
which holds the port and a random token that changes at every start.

    curl -s -H "X-Bandicoot-Token: $TOKEN" -H "Content-Type: application/json" \
         -d '{"lang": "scheme", "code": "(graphics-n-molecules)"}' \
         http://127.0.0.1:8765/api/eval

Commands from the pages, the agent, and Emacs all run on Bandicoot's main
thread.

## Privacy

With Ollama everything stays on your computer. With the other back ends, your
messages, the Bandicoot state summary, and the output of the agent's commands
are sent to that provider. Attached images go to the provider as well.
