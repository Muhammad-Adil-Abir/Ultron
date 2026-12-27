# Contributing

Thank you for helping. Please open an issue before a large change, so that we can agree on the idea first.

> No licence has been chosen for this project yet; see [LICENSE](LICENSE). Until the owner has decided, please offer ideas and bug reports, and ask in an issue before you write code.

## Report a problem

Open an issue and use the form. In ULTRON, **Settings**, **About**, **Show** and **Copy** gives you the facts we need, without private content. Security problems are reported privately; see [SECURITY.md](SECURITY.md).

Please never post keys, passwords, private documents, or files from the `data` and `vault` folders.

## Set up

1. Follow [INSTALLATION.md](INSTALLATION.md) for your system.
2. Install the developer tools too:

   ```
   python -m pip install -e ".[dev]"
   ```

   Use the Python inside `.venv`: `.venv\Scripts\python` on Windows, `.venv/bin/python` on Linux.
3. Read the [developer guide](docs/developer/DEVELOPER_GUIDE.md) and the [threat model](docs/security/THREAT_MODEL.md).

## Make a change

1. Fork the repository and create a branch.
2. Keep each change small, and add a test that fails without it.
3. Run the checks:

   ```
   ruff check .
   ruff format --check src tools
   mypy
   pytest
   python tools/check_repository.py
   ```

   GitHub runs the same checks on every pull request. Tests that need a sound card, a real model or the built app are skipped when these are missing.
4. Open a pull request and fill in the form.

Never add real keys, conversations, documents or personal paths, not even in tests.

## Rules that protect users

Changes that break these rules cannot be accepted:

- No new action without a level, a confirmation rule, a check afterwards and tests. There is no general command runner.
- No network use outside `cloud_ai/gate.py`.
- Text from files, web pages, pictures or an AI answer never starts an action.
- No home-made cryptography.
- Every message to the user is plain, honest and addressed to "Sir", which the user can change in Settings.
- A change to one manual needs the same change in the other language.
