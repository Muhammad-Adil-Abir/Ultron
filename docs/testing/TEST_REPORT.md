# Test report

ULTRON 1.1.0rc1. This file is written by `tools/report_tests.py` from the evidence files in `docs/testing/results`.

**No test has run on a real Windows PC, a real USB drive, a real microphone or a real cloud provider.** "Windows files under Wine" means the real Windows
version of Python, Qt, llama.cpp and ULTRON, running on Linux through Wine. That is strong evidence for the program, but it is not a Windows test.

## Summary

| Place | Automated tests with a catalogue number that passed | Failed |
|---|---|---|
| Linux | 744 | 0 |
| Windows files under Wine | 748 | 0 |
| Real Windows PC | none run | - |

Catalogue tests not run anywhere: T-18, T-19. Only partly run: T-05, T-28, T-44, T-45, T-55.

## Runs

| Place | Evidence | Date | System | Python |
|---|---|---|---|---|
| Linux | `linux.json` | 2026-12-27 19:03:08 | Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39 | 3.14.6 |
| Linux | `linux-sound.json` | 2026-12-27 19:03:36 | Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39 | 3.14.6 |
| Windows files under Wine | `windows.json` | 2026-12-27 13:27:18 | Windows-10-10.0.19043-SP0 | 3.14.6 |
| Windows files under Wine | `windows-sound.json` | 2026-12-27 13:04:16 | Windows-10-10.0.19043-SP0 | 3.14.6 |
| Windows files under Wine | `windows-package.json` | 2026-12-27 13:35:31 | Windows-10-10.0.19043-SP0 | 3.14.6 |

## Results by catalogue number

The number in brackets counts the automated tests behind the result.

| ID | Test | Linux | Windows files under Wine | Limits, and what is still open |
|---|---|---|---|---|
| T-01 | Open and close 50 times, including forced stops | PASS (4) | PASS (5) | 50 rounds, every third one killed without warning. Real Windows: not run. |
| T-02 | Run from three drive letters, and from paths with spaces and Bangla letters | PASS (7), 3 not run | PASS (9), 4 not run | Three drive letters and a Bangla folder name with spaces, under Wine. A real USB drive: not run. |
| T-03 | Missing, damaged and older settings files | PASS (3) | PASS (3) |  |
| T-04 | Marked fake secrets sent through every log path | PASS (15) | PASS (15) |  |
| T-05 | Run as a normal Windows user | NOT RUN | PARTLY (2), 1 not run | The program file asks for normal rights only. Starting it as a standard user on real Windows: not run. |
| T-06 | Code style, type and layer checks, plus a search for custom cryptography | PASS (3) | PASS (3) |  |
| T-07 | Upgrade an old database, then roll back | PASS (2) | PASS (2) |  |
| T-08 | Kill the program at random moments during writing | PASS (6) | PASS (6) |  |
| T-09 | Window at four sizes and at 100%, 150% and 200% scaling | PASS (35) | PASS (35) | Text at 100, 150 and 200%. Windows display scaling on a real screen: not run. |
| T-10 | Use the window while the AI is busy | PASS (2) | PASS (2) |  |
| T-11 | Reduced motion on | PASS (1) | PASS (1) |  |
| T-12 | Contrast of every text and background pair, and keyboard-only use | PASS (37) | PASS (37) | Contrast, Tab order and control names. A real screen reader: not run. |
| T-13 | Compare status panel with independent readings | PASS (1) | PASS (1) |  |
| T-14 | Every fixed message, 200 AI replies and spoken text | PASS (205) | PASS (205) | 200 reply shapes built for this test, all fixed messages, and spoken text. Not 200 live AI replies. |
| T-15 | Load and unload a model 20 times | PASS (1) | PASS (1) |  |
| T-16 | Load a model with too little free memory | PASS (1) | PASS (1) |  |
| T-17 | Damaged, oversized and unapproved model files | PASS (4) | PASS (4) |  |
| T-18 | Local model benchmark on a real PC | NOT RUN | NOT RUN | NOT RUN. Needs a real PC. The speed test in Settings, AI models does it. Workspace numbers are in the benchmark report. |
| T-19 | USB speed, measured apart from AI speed | NOT RUN | NOT RUN | NOT RUN. Needs a real USB drive. |
| T-20 | Record all connections in a full Local AI session, including attempts to use voice and vision | PASS (7) | PASS (6), 1 not run | All connections were recorded by Linux itself. The same recording on real Windows: not run. |
| T-21 | Simulated provider: success, timeout, wrong key, limit reached, server error, broken reply, lost connection | PASS (21) | PASS (21) | A simulated provider that follows the published formats. No real provider was contacted, because there were no keys. |
| T-22 | Retry and cost cap limits | PASS (3) | PASS (3) |  |
| T-23 | Cancel local and cloud answers midway | PASS (4) | PASS (4) |  |
| T-24 | Compare usage totals with provider reports | PASS (1) | PASS (1) | Compared with the simulated provider's numbers, not with a real bill. |
| T-25 | Search every file on disk for a test key | PASS (3) | PASS (3) |  |
| T-26 | Every combination of mode, privacy level and connection state | PASS (108) | PASS (108) |  |
| T-27 | Send documents and images to the cloud | PASS (7) | PASS (7) |  |
| T-28 | Scored conversations in English and Bangla: follow-ups, unclear requests, corrections, code review, uncertainty | PARTLY (55) | PARTLY (55) | Only the understanding of 52 commands and sentences was tested, in English, Bangla and mixed text. The scored conversations need the recommended model or a cloud key: NOT RUN. |
| T-29 | Force each action to fail | PASS (4) | PASS (5) |  |
| T-30 | Suggest, approve, edit and delete memories and history | PASS (10) | PASS (10) |  |
| T-31 | Ordinary, Bangla, damaged, huge and hostile documents | PASS (13) | PASS (13) |  |
| T-32 | Known questions against known documents | PASS (4) | PASS (4) | 20 questions about a 20-page document, word search only. 19 of 20 found. |
| T-33 | Voice OFF, checked with Windows' microphone record | PASS (7) | PASS (6), 1 not run | Checked with a virtual sound card, whose own list showed no recording while voice was off. The microphone record of real Windows: not run. |
| T-34 | Switch voice off in mid-sentence | PASS (4) | PASS (3), 1 not run |  |
| T-35 | Vision use with and without a share action | PASS (3) | PASS (3) | On a virtual screen. |
| T-36 | Every action type at every permission level | PASS (42) | PASS (43) |  |
| T-37 | Look-alike names, shortcuts, hidden extensions and misleading paths | PASS (23) | PASS (26) |  |
| T-38 | Documents, web pages, images and file names containing hidden instructions | PASS (71) | PASS (71) |  |
| T-39 | Stop, fail, time out and try to extend a Pilot plan | PASS (15) | PASS (15) |  |
| T-40 | Compare audit records with actions performed | PASS (3) | PASS (3) |  |
| T-41 | Wrong password, altered, shortened, swapped and older vault files | PASS (11) | PASS (11) |  |
| T-42 | Back up, erase a test copy, restore | PASS (4) | PASS (4) |  |
| T-43 | Interrupted writing and sudden drive removal, using test copies | PASS (3), 1 not run | PASS (4), 1 not run |  |
| T-44 | Run on clean Windows 11 and Windows 10 without Python | NOT RUN | PARTLY (1), 1 not run | Without Python or any library outside the folder, under Wine. Clean Windows 10 and 11: NOT RUN. |
| T-45 | Eight-hour session | PARTLY (1) | PARTLY (1) | The automated test covers a very long conversation. The eight-hour session: NOT RUN. A 30-minute endurance run is in the benchmark report. |
| T-46 | Repository check for secrets, private data, licences, advisories and copied assets | Done, see tools/check_repository.py and pip-audit | - | Repository, licence and advisory checks. One advisory without a fix is open; ULTRON does not use or ship that part. |
| T-47 | English and Bangla manuals compared section by section | PASS (5) | PASS (5) | Structure, warnings, tables and pictures compared automatically. A native reader should still read the Bangla text. |
| T-48 | Search code and running program for any JARVIS link | PASS (2) | PASS (1), 1 not run |  |
| T-49 | Milestone gate: report complete, approvals recorded, claims matched to evidence | Done, see docs/progress/PROJECT_TRACKER.md | - | The tracker and this report are complete. Real approvals on your devices are still open. |
| T-50 | Full regression run | Done, see this report | - | The numbers above come from one complete run of the final code in each place. |
| T-51 | Voice Mode off, at start, after stop and after restart | PASS (6), 1 not run | PASS (5), 2 not run | Checked with a virtual sound card, whose own list showed no recording program while Voice Mode was off. The microphone record of real Windows: not run. |
| T-52 | The phrase, the popup, a question, a follow-up, goodbye and quiet time | PASS (17), 1 not run | PASS (16), 2 not run | A simulated speech provider, and recorded calls through a virtual sound card. A person at a real microphone: not run. |
| T-53 | Local AI mode with the phrase, and the listening process on its own | PASS (10), 1 not run | PASS (7), 4 not run | Connections of the listening process were recorded by the operating system during a real run. |
| T-54 | Mute and Stop in every state | PASS (6), 1 not run | PASS (5), 2 not run | Time until the microphone is closed: a few milliseconds here. Real Windows: not run. |
| T-55 | Sleep, wake-up, locked PC, a microphone that goes silent | PARTLY (5), 1 not run | PARTLY (6) | The Windows messages for sleep and locking were simulated, and so was the jump of the clock. Real sleep and a real lock: NOT RUN. |
| T-56 | Microphone missing, refused, lost, and a listening process that breaks | PASS (4) | PASS (4) | Refused and lost microphones were simulated. The privacy switch of real Windows: not run. |
| T-57 | Test of the phrase in Settings | PASS (3) | PASS (3) |  |
| T-58 | Processor and memory use of the listening process | PASS (3) | PASS (2), 1 not run | Measured on the workspace computer. Your PC: not run. |
| T-59 | Themes: default, change, own file, refused file | PASS (33) | PASS (33) |  |
| T-60 | Misses: the phrase in many voices, rooms and noise levels | PASS (2) | PASS (2) | 74 recordings here. The full measurement with 2,976 calls is in the wake-word evaluation. Your voice: NOT RUN. |
| T-61 | False alarms: hours of other speech, similar phrases, noise and music | PASS (2) | PASS (2) | A short check here. The full measurement with 12.6 hours of sound and 1,324 similar phrases is in the wake-word evaluation. Television and Bangla speech: not run. |
| T-62 | The training method checked with recordings of real people | Done, see docs/testing/WAKE_WORD_EVALUATION.md | - | 768 recordings of real people with two other phrases. Nobody has been recorded saying the real phrase. |

## Repeat the tests

See "Checks" in the [developer guide](../developer/DEVELOPER_GUIDE.md). On your PC, the program can test itself:
`ULTRON.exe --self-test C:\Users\You\ultron-report.json`. Use a fresh copy of the folder for this.
