# Changelog

## 0.2.0

First release as a standalone add-on.

- `install.sh` installs into any Bandicoot release tarball, with `--check`,
  `--uninstall`, and `--purge`.
- The agent rejects blocks that call functions that do not exist and tells
  the model which names are missing.
- The agent prompt lists common Coot functions with the signatures found in
  the running Bandicoot.
- Progress indicator: Bandicoot status bar, banner in the agent window, and
  browser tab title.
- Image attachments in the chatbot and the agent: paste, file picker, drag
  and drop, and a snapshot of the Bandicoot view.
- Claude Code back end: text is passed as UTF-8, so non-ASCII characters no
  longer fail under Bandicoot's `LANG=C`.
- Scheme interpreter: fixed rest parameters, `(define (f a . rest) ...)`
  and `(lambda (a . rest) ...)`.
- Unit tests, installer tests, and a GitHub Actions workflow.

## 0.1.0

- Chatbot, agent, and wiring pages served from inside Bandicoot.
- Back ends: Ollama, Claude Code, Anthropic, OpenAI, Gemini, and custom
  OpenAI-compatible servers.
- Bridge for Emacs with a small Scheme interpreter.
