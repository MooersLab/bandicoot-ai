![Version](https://img.shields.io/static/v1?label=bandicoot-ai&message=0.2.0&color=brightcolor)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/)

# bandicoot-ai

AI chatbot and agent panels for [Bandicoot](https://github.com/fraser-lab/bandicoot), the macOS and Linux fork of the model-building program Coot 0.9.

`bandicoot-ai` is an add-on. It installs into the folder of a Bandicoot release tarball with one command and needs nothing beyond what Bandicoot already ships.

- **Chatbot window.** Ask questions about model building and Coot scripting. Suggested commands run in Bandicoot with one click.
- **Agent window.** Give a task in plain language. The agent runs Coot commands step by step and asks before it changes your model.
- **Wiring window.** Choose the model behind each panel: a local model through Ollama, Claude Code, or a hosted API (Anthropic, OpenAI, Google Gemini, or any OpenAI-compatible server).
- **Bridge for other programs.** Emacs and scripts can send Scheme or Python to a running Bandicoot.

![Home page of the Bandicoot AI panels, with tiles for the chatbot, the agent, and the wiring page above a list of the loaded molecules](images/bandicootAI-home.png)

*The home page opens in your browser when Bandicoot starts with `bcoot-ai`. The line at the top right shows how many molecules are loaded and which back end powers each panel.*

An analogy may help. Bandicoot is the workshop, and this add-on installs an intercom in it. You speak into the intercom from the browser, a model at the other end decides which tools to pick up, and every action still happens on the bench in front of you, where you can approve or decline it.

## Requirements

- Bandicoot installed from a release tarball (tested with 0.3.1.2), on macOS or Linux.
- A web browser.
- At least one model back end. See [Choosing a model](#choosing-a-model).

No Python packages are installed. The add-on uses only the standard library of the Python that Bandicoot bundles.

## Install

```sh
git clone https://github.com/MooersLab/bandicoot-ai.git
cd bandicoot-ai
./install.sh ~/software/bandicoot-0.3.1.2
```

Replace the last argument with the folder that you extracted from the Bandicoot tarball. It is the folder that holds `bin/`, `lib/`, and `setup.sh`. You can leave the argument out when `bcoot` is on your `PATH`.

The installer does three things.

1. It copies the `bandicoot_ai` package and its loader into Bandicoot's Python folder.
2. It adds the launcher `bin/bcoot-ai`.
3. It appends one marked block to `coot_load_modules.py` so that Bandicoot loads the add-on. The original file is kept beside it with the suffix `.pre-bandicoot-ai`.

It never uses `sudo`, and running it again is safe. Run it again after you update this repository or install a new Bandicoot version.

| Command | Effect |
| --- | --- |
| `./install.sh DIR` | Install or update |
| `./install.sh --check DIR` | Report whether the add-on is installed |
| `./install.sh --uninstall DIR` | Remove the add-on and restore `coot_load_modules.py` |
| `./install.sh --uninstall --purge DIR` | Also remove your settings in `~/.bandicoot-ai` |

## Start

```sh
~/software/bandicoot-0.3.1.2/bin/bcoot-ai
```

`bcoot-ai` takes the same arguments as `bcoot`. Bandicoot starts and the home page of the panels opens in your browser. Go to **Wiring** first, pick a model, and press **Test**.

You can also start the panels from a Bandicoot that is already running. Open Calculate, Scripting, Python and type one of these commands.

```python
open_ai_chat()      # chatbot window
open_ai_agent()     # agent window
open_ai_wiring()    # model wiring window
stop_ai_panels()    # stop the local server
```

Nothing listens on the network unless you start the panels in one of these ways or tick "Start with Bandicoot" on the Wiring page.

## Choosing a model

| Back end | What you need | Where your data goes |
| --- | --- | --- |
| Ollama | [Ollama](https://ollama.com) running locally with a pulled model | Stays on your computer |
| Claude Code | The `claude` command, installed and signed in | Anthropic |
| Anthropic API | An API key, or `ANTHROPIC_API_KEY` in the environment | Anthropic |
| OpenAI API | An API key, or `OPENAI_API_KEY` | OpenAI |
| Google Gemini API | An API key, or `GEMINI_API_KEY` | Google |
| Custom | The address of an OpenAI-compatible server, such as LM Studio | That server |

Each back end has a **List models** button and a **Test** button on the Wiring page. Settings are stored in `~/.bandicoot-ai/config.json`, readable only by you. API keys are never sent back to the browser.

![Wiring page with the back-end menu open, listing Ollama, Claude Code, the Anthropic, OpenAI, and Google Gemini APIs, and a custom OpenAI-compatible server](images/bandicootAI-wiring.png)

*The top of the Wiring page. The chatbot and the agent can use different back ends. The same card sets the approval rule, the step limit, and the reply timeout of the agent.*

The agent needs a capable model. Small local models often call Coot functions that do not exist. The agent catches those calls before they run, but a stronger model finishes tasks in fewer steps.

## Using the chatbot

Ask a question in plain language, for example "How do I add a nucleotide to the end of a chain from the Python console?" The chatbot answers in text and gives any commands as code blocks. Each Python or Scheme block has a "Run in Bandicoot" button, and the output appears under the block.

![Chatbot window with the Chatbot tab selected, the buttons for attaching an image and taking a snapshot of the Bandicoot view, the message box, the tick box for sending the Bandicoot state, and the Send and New chat buttons](images/bandicootAI-chatbot.png)

*The chatbot window before the first message.*

- **Bandicoot state.** While the "send Bandicoot state" box is ticked, each message carries the list of loaded molecules, the view centre, and the active residue, so the chatbot can refer to your session.
- **Images.** Attach or paste screenshots in the same way as in the agent window.
- **Nothing runs by itself.** The chatbot only suggests commands. A command runs when you press its button.

## Using the agent

Type a task, for example "List the chains in molecule 0 and go to the first residue of chain B." The agent replies with a block of Python, the block runs inside Bandicoot, and the output goes back to the model. This repeats until the task is done.

![Agent window with the status banner reading Idle, the buttons for attaching an image and taking a snapshot of the Bandicoot view, the message box, and the approvals selector](images/bandicootAI-agent.png)

*The agent window before a task. The banner above the message box reports whether the agent is idle, working, waiting for approval, or finished.*

- **Approvals.** By default, commands that only read or change the view run at once. Everything else, including refinement, mutation, deletion, and saving, waits for you to press "Approve and run". The selector under the message box changes this to "ask before every command" or "off".
- **Progress.** The Bandicoot status bar, a banner in the agent window, and the browser tab title all show whether the agent is still working.
- **Images.** Paste a screenshot into the message box, attach a file, or press "Snapshot of Bandicoot view" to show the agent what you see.
- **Safety net.** Coot keeps its usual backups, so Undo works on the agent's edits.

The full guide is in [docs/AI_PANELS.md](docs/AI_PANELS.md).

## Driving Bandicoot from other programs

While the panels server runs, it also accepts code on a local bridge. The port and a random token are written to `~/.bandicoot-ai/bridge.json` at every start.

```sh
PORT=$(python3 -c "import json,os;print(json.load(open(os.path.expanduser('~/.bandicoot-ai/bridge.json')))['port'])")
TOKEN=$(python3 -c "import json,os;print(json.load(open(os.path.expanduser('~/.bandicoot-ai/bridge.json')))['token'])")
curl -s -H "X-Bandicoot-Token: $TOKEN" -H "Content-Type: application/json" \
     -d '{"lang": "scheme", "code": "(graphics-n-molecules)"}' \
     http://127.0.0.1:$PORT/api/eval
```

Bandicoot has no Guile, so Scheme is evaluated by a small interpreter in this package that maps each procedure onto the matching Python function. `(valid-model-molecule? 0)` calls `valid_model_molecule_qm(0)`. The interpreter covers the subset that Coot scripts use. It has no macros or continuations.

The Emacs package `bandi-coot` uses this bridge to send Emacs Lisp forms to Bandicoot.

## Security

- The server listens on 127.0.0.1 only, and every request must carry the token.
- The token changes each time the server starts.
- The agent runs code inside Bandicoot with your permissions. Keep approvals on unless you trust the model and the task.
- With any back end other than Ollama, your messages, a summary of the loaded molecules, the output of the agent's commands, and attached images are sent to that provider.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| `bcoot-ai` starts Bandicoot but no page opens | Type `open_ai_panels()` in the Python console and read the message in the terminal |
| "This page needs the session token" | Open the page from Bandicoot again; the token changed at restart |
| "Cannot reach http://127.0.0.1:11434" | Start Ollama, or correct the address on the Wiring page |
| "The claude command was not found" | Give the full path to `claude` on the Wiring page |
| The agent keeps calling functions that do not exist | Wire the agent to a stronger model |
| The add-on disappeared after a Bandicoot update | Run `./install.sh` on the new folder |

Set `BANDICOOT_AI_VERBOSE=1` before starting Bandicoot to log each request in the terminal.

## Development

```sh
make test            # unit tests and installer tests; Bandicoot is not needed
make install BANDICOOT=~/software/bandicoot-0.3.1.2
```

The tests use a stand-in for Coot, a scripted stand-in for Ollama, and a mock Bandicoot folder. They run on Python 3.10 and newer.

| Path | Contents |
| --- | --- |
| `bandicoot_ai/` | The package: server, agent, back ends, Scheme interpreter, web pages |
| `bandicoot_ai_loader.py` | Entry points that Bandicoot loads at startup |
| `bin/bcoot-ai` | Launcher |
| `install.sh` | Installer and uninstaller |
| `docs/AI_PANELS.md` | User guide |
| `patches/` | Optional native menu for source builds |
| `tests/` | Tests |

## Status

This is an early release. The tests exercise the code against stand-ins, and the hosted API back ends have not yet been run against the live services. Reports of what works and what does not are welcome.

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines on how to submit issues, feature requests, and pull requests. This project follows the [Contributor Covenant Code of Conduct](CODE_OF_CONDUCT.md).

## Citation

If you use bandicoot-ai in your work, please cite it as described in [CITATION.md](CITATION.md).

## License

GPL-3.0-or-later, the same license as Bandicoot and Coot. See [LICENSE](LICENSE).

`bandicoot-ai` is an independent add-on and is not part of the Bandicoot project.

## Update table

| Version | Changes                                                      | Date              |
|:---------|:--------------------------------------------------------------|:-------------------|
| 0.1.0   | Initiate project. Chatbot, agent, and wiring pages served from inside Bandicoot, with a bridge for Emacs. | 2026 November 20 |
| 0.2.0   | Released as a standalone add-on with an installer. Added the function-name check, the progress indicator, image attachments, tests, badges, funding, and this update table. | 2026 December 03 |

## Sources of funding

- NIH: R01 CA242845
- NIH: R01 AI088011
- NIH: P30 CA225520 (PI: R. Mannel)
- NIH: P20 GM103640 and P30 GM145423 (PI: A. West)
