# Contributing to bandicoot-ai

Thank you for considering a contribution to **bandicoot-ai**!
The following guidelines help keep the process smooth for everyone.

## Reporting bugs

If you find a bug, please open an issue using the
[bug report template](https://github.com/MooersLab/bandicoot-ai/issues/new?template=bug_report.md).

Include:

- A clear, descriptive title.
- Steps to reproduce the problem.
- Expected and actual behavior.
- Your environment (OS, Bandicoot version, bandicoot-ai version, and the
  model back end that you used).

Please remove API keys, tokens, and unpublished coordinates from anything
that you paste. The file `~/.bandicoot-ai/config.json` can hold API keys, so
do not attach it.

## Suggesting features

Feature ideas are welcome. Please open an issue using the
[feature request template](https://github.com/MooersLab/bandicoot-ai/issues/new?template=feature_request.md).

Describe the problem you want to solve, your proposed solution,
and any alternatives you considered.

## Development setup

1. Fork and clone the repository:

   ```bash
   git clone https://github.com/<your-fork>/bandicoot-ai.git
   cd bandicoot-ai
   ```

2. Install development dependencies:

   There are none. The package uses only the Python standard library, and
   the tests need Python 3.10 or newer and Bash.

3. Run the tests:

   ```bash
   make test
   ```

   The tests use a stand-in for Coot, a scripted stand-in for Ollama, and a
   mock Bandicoot folder, so Bandicoot is not needed.

4. To try your changes in a real Bandicoot, install your working copy:

   ```bash
   make install BANDICOOT=/path/to/bandicoot-folder
   ```

   Restart Bandicoot with `bcoot-ai` afterwards.

## Pull request process

1. Create a feature branch from `main`:

   ```bash
   git checkout -b feature/your-feature-name
   ```

2. Make your changes in small, focused commits.

3. Write or update tests to cover your changes.

4. Run the full test suite and confirm it passes.

5. Push your branch and open a pull request against `main`.

6. Describe in the pull request what you changed and how you tested it.

7. Wait for a maintainer review. Address any feedback promptly.

## Commit message conventions

Use the following format:

```
<type>: <short summary>

<optional body explaining the "why">
```

Types: `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `chore`.

## Code style

- Follow the existing code style in the repository.
- Use only the Python standard library. Bandicoot bundles its own Python,
  and the add-on must install without `pip`.
- Keep the web pages free of inline scripts and inline styles. The server
  sends a content security policy that blocks them.
- Keep `install.sh` compatible with Bash 3.2, which is the version that
  macOS ships.
- Add an entry to the Update table in `README.md` and to `CHANGELOG.md`.

## Code of conduct

This project follows the [Contributor Covenant Code of Conduct](CODE_OF_CONDUCT.md).
By participating, you agree to uphold this code. Please report
unacceptable behavior to blaine-mooers@ou.edu.
