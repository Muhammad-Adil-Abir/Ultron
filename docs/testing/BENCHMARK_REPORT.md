# Benchmark report

**These numbers are from the development workspace, not from a normal PC.** It has 2 processor cores and 7.8 GB of memory, and runs Linux. The
model is the 98 MB starter model. The recommended model is 28 times larger, so it will be much slower. Your own numbers come from **Settings**, **AI models**, **Run the speed test**.

## Program

| Measure | Target | Here |
|---|---|---|
| Start to usable window | 5 s from the PC, 10 s from USB | 0.4 to 0.59 s, 5 starts |
| Processor use while idle | under 3% | 1.9% |
| Memory without a model | under 700 MB | 140 MB |
| Longest pause of the window while an answer streams | 100 ms | under 100 ms in every run, on Linux and with Windows files under Wine |
| Stop an answer | 1 s | under 1 s, tested with local and cloud answers |
| Switch the microphone off | 0.2 s | under 0.2 s, tested with a virtual sound card |
| Correct passage among the first five | 85% | 95% (19 of 20 questions) |
| Outside connections in Local AI mode | 0 | 0, recorded by the operating system |

## Local AI with the starter model

| Case | First word | Reads, tokens a second | Writes, tokens a second |
|---|---|---|---|
| Short text, 1 thread | 0.02 s | 739 | 125 (89 to 138) |
| Long text, 1 thread | 0.41 s | 1075 | 81 (75 to 93) |
| Short text, 2 threads | 0.01 s | 1043 | 240 (223 to 267) |
| Long text, 2 threads | 0.38 s | 1156 | 167 (166 to 175) |

Five runs each; the middle value is shown, and the range in brackets. Loading took 0.3 s. The engine used 344 MB.

## Endurance

The real window answered 2,995 questions and commands in 30 minutes. Every round it also indexed and searched a document and opened Settings. Every
fifth round it made a backup, unloaded the model, and locked and opened the vault.

| | After 6 minutes | At the end |
|---|---|---|
| Memory of the main program | 189 MB | 207 MB |
| Threads | 5 | 5 |
| Open files | 13 | 13 |

Memory rose slowly to the end. Separate measurements found the main cause: every time Settings opens and closes, about 30 KB stay in use. It comes from Qt's own
number fields and choice lists, and a window with only those showed it too. A hundred visits to Settings cost about 3 MB until ULTRON closes. Commands, documents, locking and
unlocking kept nothing. An answer of the local AI kept 1 to 3 KB.

Answers that the check marked: 2, of 2,995. It looks for "Sir" with a capital letter. In these cases the starter model had written "sir" with a small
letter, which ULTRON accepts. No question failed. The database was healthy at the end.

This is not the eight-hour session of test T-45, which has not been run.

## Waiting for the phrase

In Voice Mode the whole program used 7% of one processor core with steady noise at the microphone, and 1.6% in silence. The
listening process held 52 MB. It reacted 0.7 seconds after the start of the phrase, and the microphone closed within 3 ms of Stop.
Hits and false alarms are in the [wake-word evaluation](WAKE_WORD_EVALUATION.md).

## Not measured

- Speed on a real PC, and with the recommended model (T-18)
- USB drive speed (T-19)
- Real cloud, speech and picture answers

The raw numbers are in `docs/testing/results`.
