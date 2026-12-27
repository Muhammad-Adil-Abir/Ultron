# Architecture

ULTRON is one Windows program with small helper programs. Each helper has only the access it needs.

```
ULTRON.exe (interface, routing, vault, database)      no internet access
  |-- llama-server.exe      local AI, this PC only, new random key at each start
  |-- network gate          the only part with internet, listed provider addresses only
  |-- listening helper      only while Voice Mode is on: holds the microphone, no network, waits for "Hey, ULTRON"
  `-- document reader       opens one untrusted file, no network, memory and time limits, then exits
```

`core/child.py` starts the helpers. On Windows a job object ends them when ULTRON ends, even after a crash.

## Parts

| Folder in `src/ultron` | Job | May use |
|---|---|---|
| `core` | Paths, settings, logs, errors, events, network guard, child programs | nothing else |
| `data` | Encrypted database, history, memory, cost ledger, record of actions | `core` |
| `security` | Vault, backup, program check | `core`, `data` |
| `local_ai` | Model files, approval, llama.cpp, speed test, resource readings | `core` |
| `cloud_ai` | Provider table, network gate, cost and privacy rules | `core`, `data` |
| `knowledge` | Document reader, passages, search | `core`, `data` |
| `desktop_control` | Actions, targets, permissions, pipeline, Pilot, Windows calls | `core`, `data`, `intelligence.commands` |
| `intelligence` | Personality and command rules | `core`, action types |
| `voice` | Sound card, speech detection, the phrase "Hey, ULTRON", Voice Mode, one spoken conversation | `core`, `cloud_ai`, `intelligence` |
| `orchestration` | Router and assistant, which join the parts for one turn | all above |
| `app.py` | Builds everything; used by the interface, tests and diagnostics | all above |
| `interface` | Windows, the popup, the small bar and the themes | `app.py` |
| `launcher` | Start, start errors, self-test | all |

`tests/unit/test_core.py` checks this table on every run: a forbidden import fails the build.

## One turn

1. The text is checked for secrets. If it holds one, no AI sees it.
2. Fixed rules in `intelligence/commands.py` look for a command. An AI may only fill in one of the listed actions, from the user's own words, when no rule matched.
3. A command goes through `desktop_control/pipeline.py`: interpret, check the target, check permission, set the level, ask, do, verify, report. The success message is written from the check, never by an AI.
4. Anything else goes to `orchestration/router.py`, one pure function that decides from mode, privacy and what is ready. See the table below.
5. Private content for the cloud needs the consent window. It is drawn from the same object that is sent, so the preview cannot differ.
6. The reply gets the form of address if it lacks one, and inherits the privacy level of its question.

| Mode | General | Personal | Private |
|---|---|---|---|
| Local AI | Local | Local | Local |
| Cloud AI | Cloud | Ask, or cloud if allowed in Settings | Ask |
| Automatic | Cloud if ready, else local | Local, or as General if allowed in Settings | Local if ready, else ask |

Secrets are refused in every mode.

## Voice Mode

```
off --Hands-Free--> starting --> idle --"Hey, ULTRON"--> active --goodbye or quiet time--> idle
                                   |                        |
                                   |                     typing   (Local AI mode, locked vault, or the user types)
                                   +--mute--> muted      +--lock or sleep of the PC--> paused --> idle
any state --Hands-Free, Turn off or "stop listening"--> off
```

| State | Listening helper | Microphone | On the screen | Sound that leaves the helper |
|---|---|---|---|---|
| off | does not run | closed | the normal window | none |
| idle | compares sound with the phrase | open | small still bar, tray icon | none |
| active | passes sound to ULTRON | open | popup with the core, red microphone line | to ULTRON; complete sentences go to the speech service through the network gate |
| typing | waits for orders | closed | popup for typing | none |
| muted, paused | waits for orders | closed | small bar says so | none |

`voice/ear.py` is the helper, `voice/wake.py` finds the phrase, `voice/mode.py` is the table above, and `voice/session.py` is one conversation. The helper starts with a network guard that refuses every address, even this PC's own. It keeps the numbers of the last two seconds, and 160 ms of sound so that a quick question does not lose its first word. Every change of state throws both away.

The helper is a separate process for two reasons. The part that hears everything has no way to send anything, and ending the process closes the microphone in every case. ULTRON ends the helper when Voice Mode is switched off. A Windows job object ends it if ULTRON crashes.

The phrase goes through three small networks. The first two turn sound into tones and then into a general description of speech. They come from the openWakeWord family, and the second is Google's speech embedding model. The third is ULTRON's own and was trained for this phrase; see [the wake-word evaluation](../testing/WAKE_WORD_EVALUATION.md).

## Themes

`interface/theme.py` reads a theme from a JSON file: colours, font names, corner radius and a few choices such as the style of the core. Two themes come with ULTRON in `assets/themes`. Users can add files to `data/themes`. A theme cannot hold code, addresses or file names, and it is refused if any text would have a contrast under 4.5 to 1. All windows ask `theme.current`, so a change shows at once.

The default theme, Neural Interface, follows a reference picture. Its drawings are original: `tools/make_core.py` calculates the particle core, and `interface/particles.py` draws the rings and gives the core its colours.

## Privacy levels

The level comes from where data came from, not from guessing what it means. Typed text is General. Memory is Personal. Documents, attached files, pictures and answers about them are Private, and so are follow-up questions.

## Data on the drive

| Folder | Content | Encrypted |
|---|---|---|
| `vault` | Wrapped main key and cloud keys | Yes, AES-256-GCM |
| `data/ultron.db` | History, memory, document text, permissions, record of actions, costs | Yes, SQLCipher |
| `data/settings` | Settings and fingerprints of approved models | No |
| `data/logs` | Technical log, secrets removed, 14 days | No |
| `recovery` | Backups and data replaced by a restore | Backups yes |
| `models` | Model files | No |

The main key is random. The password (Argon2id) and the printed recovery key each unlock a copy of it. Keys for the database, secrets, record of actions and each backup are derived from it with HKDF.

## Decisions that differ from the M0 plan

| M0 plan | Built | Why |
|---|---|---|
| Crimson Reactor as the only look | Themes, with Neural Interface as the default | A reference picture was supplied on 27 December 2026 |
| No wake word (S-05) | "Hey, ULTRON", found on this PC | Changed on 27 December 2026 |
| Reactor in Qt Quick | QPainter | Smaller package, no graphics driver needed |
| sqlite-vec | Vectors in the database, compared in Python | One less compiled part, and quick enough for a personal library |
| PyInstaller | Python runtime in a folder with a small native starter | Files can be checked one by one, nothing unpacks to a temporary folder |
| Gemini speech over the older interface | Interactions interface | The provider moved it |
| Windows tests on GitHub | Windows files under Wine | The project was not on GitHub during development |
