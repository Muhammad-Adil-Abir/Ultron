# ULTRON Portable AI

A private AI desktop assistant for Windows that lives in one folder, on your PC or on a USB drive. It can think on your own PC or with a cloud provider that you choose, and it asks before it does anything that matters.

![The ULTRON main window](docs/user-manual/images/main.png)

> **Status:** version 1.1.0, release candidate 1. All automated tests pass on Linux and with the Windows files under Wine. It has not been tested on a real Windows PC yet. See the [test report](docs/testing/TEST_REPORT.md).

**New here?** You do not need to know programming. Go to [Install the ready-made Windows app](#option-a-the-ready-made-windows-app).

## Contents

1. [Project overview](#project-overview)
2. [Key features](#key-features)
3. [Screenshots](#screenshots)
4. [Technologies and frameworks](#technologies-and-frameworks)
5. [Project architecture](#project-architecture)
6. [Folder and file structure](#folder-and-file-structure)
7. [System requirements](#system-requirements)
8. [Installation](#installation)
9. [First setup, step by step](#first-setup-step-by-step)
10. [Environment variables](#environment-variables)
11. [Run the project](#run-the-project)
12. [Build the Windows app](#build-the-windows-app)
13. [Use ULTRON](#use-ultron)
14. [API documentation](#api-documentation)
15. [Troubleshooting](#troubleshooting)
16. [Publish a release](#publish-a-release)
17. [Contributing](#contributing)
18. [Licence](#licence)
19. [Credits](#credits)

## Project overview

ULTRON is a personal assistant with its own window. You type or speak, and it answers, reads your documents, looks at pictures you share, and opens apps, files and websites after you approve.

You choose where it thinks:

| Mode | What goes online |
|---|---|
| Local AI | No AI request and no speech. The phrase “Hey, ULTRON” still works on the PC |
| Cloud AI | Your questions. Documents, pictures and other private content only after you see and approve exactly what will be sent |
| Automatic | General questions, when a key is ready. Private content stays on the PC when a local model is ready; otherwise ULTRON asks |

ULTRON has no telemetry and no update check. More in the [privacy notes](docs/security/PRIVACY.md).

## Key features

- Answers in English and Bangla, with a local model through [llama.cpp](https://github.com/ggml-org/llama.cpp), or with Groq, Google Gemini, OpenAI or Anthropic
- Reads PDF, Word and text files, and shows the passages and pages behind each answer
- Looks at a picture, or at an area of the screen that you share
- Voice Mode waits for “Hey, ULTRON”. The phrase is recognised on the PC, and the microphone is closed while voice is off
- Opens apps, folders, files and websites, finds files, and runs short plans that you approve (Pilot)
- Remembers only what you approve
- Encrypts conversations, memory, documents and keys in a vault, and makes encrypted backups
- Two themes, and your own themes from a simple text file

**What it does not do:** it does not delete, move or rename files, run terminal commands, install programs, send messages, make payments, or type and click in other programs. These are left out on purpose.

## Screenshots

| “Hey, ULTRON” opens the popup | An answer with its source |
|---|---|
| ![The popup while ULTRON listens](docs/user-manual/images/popup.png) | ![An answer with its source](docs/user-manual/images/sources.png) |

| ULTRON asks before it sends something private | Settings for local AI models |
|---|---|
| ![The question before sending](docs/user-manual/images/consent.png) | ![AI model settings](docs/user-manual/images/models.png) |

All pictures come from the real program. The [manual](docs/user-manual/english/manual.md) has more.

## Technologies and frameworks

| Part | Technology |
|---|---|
| Language | Python 3.14 |
| Interface | Qt for Python (PySide6 6.12), drawn with Qt Widgets |
| Local AI | llama.cpp server with GGUF models |
| Cloud AI | Groq, Google Gemini, OpenAI and Anthropic, through HTTPX |
| Wake phrase | pyopen-wakeword (TensorFlow Lite) and a small network trained for this project |
| Sound | sounddevice (PortAudio) |
| Data | SQLite with SQLCipher encryption |
| Encryption | cryptography: AES-256-GCM, Argon2id, HKDF |
| Documents | pypdfium2, python-docx, Pillow |
| Settings and checks | Pydantic |
| Quality | pytest, Hypothesis, Ruff, mypy, GitHub Actions |

The exact versions are in [pyproject.toml](pyproject.toml), and the locked versions of the Windows app in [packaging/requirements-windows.txt](packaging/requirements-windows.txt).

## Project architecture

ULTRON is one program with small helpers. Each helper has only the access it needs.

```
ULTRON (interface, routing, vault, database)          no internet access
  |-- llama-server          local AI, this PC only, new random key at each start
  |-- network gate          the only part with internet, listed provider addresses only
  |-- listening helper      only while Voice Mode is on: microphone, but no network
  `-- document reader       opens one untrusted file, no network, then exits
```

Commands for the PC always follow the same path: understand, check the target, check permission, ask, do, verify, report. An AI answer can never start an action. The full description is in [ARCHITECTURE.md](docs/architecture/ARCHITECTURE.md), and the risks in the [threat model](docs/security/THREAT_MODEL.md).

## Folder and file structure

```
ultron-portable-ai/
|-- src/ultron/             the program
|   |-- launcher/           start, start errors, self-test
|   |-- interface/          windows, popup, small bar, themes
|   |-- orchestration/      decides which part answers
|   |-- intelligence/       personality and command rules
|   |-- local_ai/           local models and the llama.cpp engine
|   |-- cloud_ai/           providers, network gate, costs
|   |-- voice/              microphone, wake phrase, Voice Mode
|   |-- knowledge/          documents and search
|   |-- desktop_control/    opening things, permissions, Pilot
|   |-- security/           vault, backup, program check
|   |-- data/               encrypted database
|   |-- core/               paths, settings, logs, network guard
|   `-- assets/             fonts, icons, themes, wake phrase network
|-- tests/                  unit, integration, interface, end-to-end and security tests
|-- tools/                  build, manuals, reports, checks
|-- packaging/              locked Windows packages, licence texts
|-- docs/                   manuals (English, Bangla), architecture, security, test results
|-- .github/                automatic checks, issue and pull request forms
|-- pyproject.toml          project settings and dependencies
|-- .env.example            the optional environment variables, explained
|-- INSTALLATION.md         detailed installation guide
|-- CONTRIBUTING.md         how to help
`-- LICENSE                 licence status
```

There is no `requirements.txt`: this project keeps its dependencies in `pyproject.toml`.

## System requirements

| | Minimum | Recommended |
|---|---|---|
| Windows | Windows 10 version 1809, 64-bit | Windows 11 |
| Processor | 4 cores with AVX2 (most PCs since 2015) | 6 cores or more |
| Memory | 8 GB | 16 GB |
| Free space | 1 GB, plus the model | 10 GB |

- **Ready-made app:** nothing else. Python is inside.
- **From source:** Python 3.14 or newer, and about 500 MB for the packages. Git is optional.
- **Linux:** works for development. Opening apps and Pilot are for Windows only.
- **Optional:** a key from a cloud provider. Spoken questions need one with speech, such as Groq.

## Installation

### Option A: the ready-made Windows app

This is the best choice for most people.

1. Open the [Releases page](../../releases) of this repository. If it is empty, no app has been published yet: use option B.
2. Download `ULTRON-1.1.0rc1-windows-x64.zip`. For answers without internet, also download `ULTRON-1.1.0rc1-starter-model.zip`.
3. Right-click each ZIP, choose **Extract All**, and extract both into the same place, so that the two `ULTRON` folders join.
4. Open the `ULTRON` folder and double-click `ULTRON.exe`.

Nothing is installed, and no administrator rights are needed.

Windows may say “Windows protected your PC”, because the app is not signed. Compare the ZIP with `SHA256SUMS.txt` from the same page before you choose **More info** and **Run anyway**. [How to compare](INSTALLATION.md#check-the-download).

### Option B: from the source code

1. Install [Python 3.14](https://www.python.org/downloads/).
2. On this page, press **Code**, then **Download ZIP**, and extract it. Or use Git: `git clone` with the address shown there.
3. Open a terminal in the project folder. On Windows 11, right-click inside the folder and choose **Open in Terminal**.
4. Type the commands for your system, one line at a time.

Windows (PowerShell):

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -e .
```

Linux:

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -e .
```

On Linux, some system libraries are needed too. They are listed in [INSTALLATION.md](INSTALLATION.md#linux), which also explains every step in more detail.

## First setup, step by step

1. **Tell ULTRON where to keep its data.** Only for option B. See [Environment variables](#environment-variables).
2. **Create the vault.** ULTRON offers this at the first start. Choose a password of at least 10 characters, and write the recovery key on paper. Without both, nobody can open the vault.
3. **Give ULTRON an AI.** You need at least one of these:
   - **Local:** open **Settings**, **AI models**, choose **Qwen3.5 4B** and press **Download** (2.7 GB). The small starter model works at once, but its answers are often wrong.
   - **Cloud:** open **Settings**, **Cloud**, choose a provider, paste your key and press **Save key**.
4. **Ask something.** Type in the command bar and press Enter.

With option B, local AI also needs the engine file, which is not part of the source code. [How to add it](INSTALLATION.md#6-local-ai-with-the-source-code).

Cloud keys are typed only into ULTRON's own Settings window. They are kept in the encrypted vault, and never in a file of this project.

## Environment variables

The ready-made app needs none. From source, one is required:

| Variable | Meaning |
|---|---|
| `ULTRON_HOME` | The folder for your data, vault, models and engine. ULTRON creates it if it does not exist |

Choose a folder **outside** the project folder, so that private data can never be uploaded by mistake.

The other variables are only for tests. They are explained in [.env.example](.env.example). ULTRON does not read a `.env` file by itself; set the variable in the terminal, as shown below.

## Run the project

**Ready-made app:** double-click `ULTRON.exe`.

**From source on Windows** (PowerShell, in the project folder):

```powershell
$env:ULTRON_HOME = "$HOME\ultron-data"
.venv\Scripts\python -m ultron
```

**From source on Linux:**

```bash
export ULTRON_HOME="$HOME/ultron-data"
.venv/bin/python -m ultron
```

To check that everything works, let the program test itself. It opens its window for about a minute, uses it, and writes a report. Please use a new, empty data folder for this:

```powershell
$env:ULTRON_HOME = "$HOME\ultron-test"
.venv\Scripts\python -m ultron --self-test report.json
```

Without the engine and a model, the check “local AI answers offline” fails. That is expected.

## Build the Windows app

You need this only if you want to make your own `ULTRON.exe`. The steps, from the engine to the finished ZIP, are in the [developer guide](docs/developer/DEVELOPER_GUIDE.md#build-the-windows-folder). The result is a folder and a ZIP with everything inside, including Python.

## Use ULTRON

| You want to | Do this |
|---|---|
| Ask a question | Type in the command bar and press Enter |
| Talk at once | Press the microphone button, or Ctrl+M |
| Use “Hey, ULTRON” | Press **Hands-Free**, then say the phrase |
| Open something | Type `Open Notepad` or `Open github.com`, and approve it |
| Ask about a file | Drop it on the window |
| Share a part of the screen | Press **Vision mode** and drag a box |
| Change the AI mode | Click the mode under the name, or press Ctrl+1, 2 or 3 |
| Stop anything | Press Escape |

The complete manual is available in [English](docs/user-manual/english/manual.md) and [Bangla](docs/user-manual/bangla/manual.md), also as [PDF (English)](docs/user-manual/english/manual.pdf) and [PDF (Bangla)](docs/user-manual/bangla/manual.pdf).

## API documentation

ULTRON is a desktop program. It offers no web API and opens no port for other programs. The local AI engine listens only on this PC, with a random key that changes at every start.

The start command has three options:

| Option | What it does |
|---|---|
| `--version` | Prints the version |
| `--diagnose FILE` | Writes facts for troubleshooting to a file, without private content |
| `--self-test FILE` | Opens the window, tests it, and writes the results to a file |

To add a cloud provider, an action or a theme, see the [developer guide](docs/developer/DEVELOPER_GUIDE.md).

## Troubleshooting

| What you see | What to do |
|---|---|
| “Windows protected your PC” | The app is not signed. Compare the ZIP with `SHA256SUMS.txt`, then choose **More info**, **Run anyway** |
| Smart App Control blocks the app | ULTRON cannot run on this PC until it is signed. Please do not switch your protection off |
| `py` is not recognised | Install Python 3.14 from python.org, then open a new terminal |
| `requires a different Python` during the installation | The `.venv` was made with an older Python. Delete the `.venv` folder and start again with Python 3.14 |
| “I cannot use my own folder, Sir” when started from source | `ULTRON_HOME` is not set in this terminal. See [Run the project](#run-the-project) |
| “My local AI engine file is missing, Sir” | Add the engine. See [INSTALLATION.md](INSTALLATION.md#6-local-ai-with-the-source-code) |
| “No AI is ready yet, Sir” | Add a local model or a cloud key in Settings |
| Pilot is locked when started from source | This is on purpose. Pilot works only in a built app whose safety tests passed |
| Linux: `Could not load the Qt platform plugin "xcb"` | Install the system libraries from [INSTALLATION.md](INSTALLATION.md#linux) |

More answers are in the troubleshooting guide, in [English](docs/user-manual/english/troubleshooting.md) and [Bangla](docs/user-manual/bangla/troubleshooting.md).

## Publish a release

ULTRON needs no server. To publish it means to attach the built ZIP files to a GitHub release:

1. On the repository page, choose **Releases**, then **Draft a new release**.
2. Create the tag `v1.1.0rc1`, and mark the release as a pre-release.
3. Attach the two `ULTRON-1.1.0rc1-….zip` files and `SHA256SUMS.txt`. Do not add them to the source code.
4. Press **Publish release**.

Please go through the [release checklist](docs/release/RELEASE_CHECKLIST.md) first.

## Contributing

Ideas, bug reports and changes are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) and the [code of conduct](CODE_OF_CONDUCT.md). Report security problems privately, as described in [SECURITY.md](SECURITY.md).

## Licence

**No licence has been chosen yet, so all rights are reserved.** The status is in [LICENSE](LICENSE), and the options in [LICENSE_DECISION.md](docs/release/LICENSE_DECISION.md). Parts by others keep their own licences, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Credits

- Built with the open projects listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), above all llama.cpp, Qt for Python, SQLCipher and pyopen-wakeword.
- The arrangement of the default theme follows the window of [OpenUltron](https://github.com/codeWithNitish01/OpenUltron). The code and all drawings were made for this project.
- “Ultron” is also the name of a character that belongs to others. This project is independent of its owners and uses none of their artwork.
