# Project tracker

Version 1.1.0rc1, 27 December 2026. Results are in the [test report](../testing/TEST_REPORT.md), speed in the [benchmark report](../testing/BENCHMARK_REPORT.md), and requirement by requirement in [the coverage table](../requirements/COVERAGE.md).

"Built and tested" means: written, connected, and tested on Linux and with Windows files under Wine. Nothing has been tested on a real Windows PC yet.

## Milestones

| | Milestone | State | Still open |
|---|---|---|---|
| M0 | Discovery and specification | Finished, delivered as a separate report | |
| M1 | Core: paths, settings, logs, database, network guard | Built and tested | |
| M2 | Interface | Built and tested. The look changed in M14 | Real display scaling and Narrator |
| M3 | Local AI | Built and tested with a small real model | Recommended model on a real PC |
| M4 | Cloud AI: Groq, Gemini, OpenAI, Anthropic | Built, tested with a simulated provider | One test per provider with a real key |
| M5 | Conversation, Sir personality, routing | Built and tested | Scored conversations with a good model |
| M6 | Memory, history, documents, sources | Built and tested | |
| M7 | Voice | Built, tested with a virtual microphone and a simulated speech provider | Real microphone, real speech provider |
| M8 | Vision: files and screen areas | Built and tested up to the AI | An answer about a picture from a real vision model |
| M9 | Desktop actions and Pilot | Built and tested | Real installed programs |
| M10 | Vault, encryption, record of actions, backup, restore | Built and tested | An independent security review |
| M11 | Portable Windows package | Built and tested under Wine | Clean Windows 10 and 11, a real USB drive |
| M12 | Full testing, speed, fixes | Done as far as this workspace allows | Eight-hour session, tests on a real PC |
| M13 | Manuals, developer documents, licences, repository | Done | The owner's decisions: licence, name, signing |
| M14 | New requirements of 27 December 2026: the new default theme with changeable themes, and Voice Mode with “Hey, ULTRON” | Built and tested | Real voices, microphones and rooms; sleep and lock on a real PC |

## Numbers

| | |
|---|---|
| Program | 75 Python files, about 14,000 lines, and a small starter in C |
| Tests passed | 773 on Linux, and 777 with Windows files, 5 of them on the finished package. None failed. 7 and 9 tests could not run in that place |
| Requirements with a pass | 104 of 119. The other 15 need a real PC, a good model or a cloud account |
| The phrase “Hey, ULTRON” | 98.4% of calls found in quiet and 92.4% with noise; 2 false alarms in 8.9 hours of speech. Measured with recordings, see [the evaluation](../testing/WAKE_WORD_EVALUATION.md) |
| Windows package | 76.5 MB as a ZIP and 170 MB extracted, without a model |

The GitHub workflow in `.github/workflows` had never run when this was written. Its steps were tried in a clean Ubuntu 24.04.

## What stops the rest

| Blocker | What it holds up | What would solve it |
|---|---|---|
| No test on a real PC or USB drive yet | T-18, T-19, T-44, T-45 and all real-device checks | Somebody runs the steps in the [release checklist](../release/RELEASE_CHECKLIST.md) on a real PC |
| No provider keys, and provider addresses are not reachable from the workspace | Real cloud, speech and picture answers | A key, entered in ULTRON on a real PC |
| The recommended model cannot be downloaded in the workspace | Quality in English and Bangla, real speed | One download inside ULTRON |
| No code signing certificate | Windows shows a warning, and Smart App Control blocks ULTRON | A certificate in the owner's name |
| Licence and name are undecided | Free use by others | The owner's decision |

## Roadmap from here

| Step | Needs |
|---|---|
| 1. Try 1.1.0rc1 in one new folder on a real Windows PC | A PC, and the [release checklist](../release/RELEASE_CHECKLIST.md) |
| 2. Fifty calls of “Hey, ULTRON” by a real person, and one normal evening, to set the sensitivity | Step 1 |
| 3. If voices are missed too often: record examples, only with consent, and train the phrase network again with them | Step 2 |
| 4. Provider keys, recommended model, speed and quality in English and Bangla | Step 1 and provider keys |
| 5. USB drive | Step 1 |
| 6. Name, look, licence, signing | The owner's decisions |

## Bugs found by testing, and fixed

| Found | Fixed |
|---|---|
| The window froze for up to 1.7 seconds during a long, fast answer | Text is collected and shown 16 times a second. Longest pause now about 20 to 30 ms |
| Creating or opening the vault froze the window for about a second | Moved to the background |
| At large text sizes, buttons were cut off and Settings could not be reached | Layout follows the text size, and Settings has a second button |
| The status panel read the model file again several times every 1.5 seconds | Kept in memory; 20 ms became 0.08 ms. Loading still checks the file fully |
| Every backup used the same key with a short random part | Each backup now has its own key |
| Windows' own programs were called "not signed" | Shown as "Part of Windows" |
| A broken signature was not shown in the warning colour | Shown as a warning |
| A small model could repeat itself for a whole page | Loops are noticed and stopped |
| A downloaded file that was no usable model stayed in the folder | Deleted, with a clear message |
| Two notices did not say "Sir" | Corrected. A test now checks every fixed message |
| "Show system status" could show a chance processor reading, such as 0% | It always measures at least half a second |
| Spoken commands were answered with "that answer is private" | Results are spoken, without the names of files and folders |
| Every message on screen cost about 150 KB, without a limit | The newest 150 stay on screen; the rest are in Conversations |
| Typing in the popup sent ULTRON back to waiting instead of keeping the popup open | The end of a talk by quiet time and by typing are now told apart |
| The listening process ended with a crash message when it was told to stop | It ends cleanly |
| “Hey, ULTRON” was not heard in the first 1.3 seconds after the microphone opened | The phrase finder starts with a made-up quiet room in its memory |
| The documented Windows build stopped when the output folder was given as a relative path, and on the missing numpy | The tool and the guide are corrected, and the steps were repeated from a fresh copy |
| The type check, run for Windows, rejected one line | Corrected. The checks on GitHub would have failed there |
| "Use the local AI" silently changed the mode for all later questions | Only that one question uses the local AI |

## Endurance

The real window answered 2,995 questions and commands in 30 minutes, and none failed. Two answers of the starter model said "sir" with a small letter. Memory rose slowly, from
188 MB after four minutes to 207 MB. Opening and closing Settings, which the run did 599 times, keeps about 30 KB each time. The cause is inside Qt, in its number fields and
choice lists. The first version did the same; its report wrongly said that memory had flattened out. The eight-hour session has not been run.

## Known limits of the program

- Each visit to Settings keeps about 30 KB of memory until ULTRON closes.
- The menus are in English only. Conversation, documents and one full manual are in Bangla.
- ULTRON cannot be interrupted by voice while it speaks; use Stop.
- Apps from the Microsoft Store may not be found by name.
- Scanned PDFs have no text to read; their pages can be shared as pictures.
- Search by meaning needs an extra embedding model. Word search is always on.
- The processor needs AVX2.

## Security findings

No critical or high finding is open. One library advisory without a fix (Pillow ImageMath, CVE-2026-137940) does not affect ULTRON, because that part is neither used nor shipped. What the protection cannot do is listed in the [threat model](../security/THREAT_MODEL.md). No outside expert has reviewed the program.
