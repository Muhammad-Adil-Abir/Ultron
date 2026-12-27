# Threat model

## What is protected

Conversations, memory, document text, cloud keys, the microphone, the screen, and the user's PC and files.

## Threats, protection and what remains

| Threat | Protection | Tests | What remains |
|---|---|---|---|
| A document, web page, picture or file name carries hidden instructions | Only the user can be the source of an action. Outside text is fenced and marked as information. The answer of an AI is never read as a command | T-38 | An AI may still repeat a false claim from a document in its answer |
| Private content goes online by mistake | Privacy follows the source of the data. One pure routing function. The consent window shows the exact content | T-26, T-27 | The user may approve too quickly |
| A connection in Local AI mode | The gate is stopped. The other processes block outside addresses | T-20 | The block inside Python does not cover compiled libraries, so connections were also recorded by the operating system |
| Someone finds the USB drive | Vault, database and backups are encrypted. Argon2id slows guessing | T-25, T-41 | File names, sizes, settings and models are readable. A weak password can be guessed |
| Vault or backup files are changed, cut, swapped or replaced by older ones | Every part is sealed and tied to its vault. Older secrets are reported | T-41, T-42 | A complete older copy of all files cannot be told apart from a restored drive |
| A program file is replaced, or a library is planted | Full list with fingerprints, checked at start and in Settings. Libraries load only from ULTRON's folder and Windows | T-43, T-46 | Someone who can change ULTRON can also change the check. Compare the ZIP with `SHA256SUMS.txt` |
| Harmful software already runs on the PC | Automatic lock, keys kept only while unlocked | T-30 | It can read the screen, the keyboard and memory. ULTRON cannot prevent that |
| A disguised file, shortcut or web address | The real target is shown. Programs, scripts, macros and look-alike names warn and always ask | T-37 | The user may still say yes |
| A damaged or hostile document or picture | Separate reader without network, with time and memory limits | T-31 | A flaw in a reader library could still affect that one helper process |
| A hostile or changed model file | Only approved files with a matching fingerprint. The engine listens only on this PC, with a new key each time | T-17 | A quick mark covers the start and end of the file at each load; the full fingerprint is checked at approval |
| A stolen cloud key | Encrypted, never logged, sent only to its own provider by the gate | T-04, T-25 | Cancel the key at the provider if in doubt |
| Hidden listening | Voice Mode is off at every start. A bar, a tray icon or a red line shows the microphone in every state. Off means the listening process does not run | T-33, T-51, T-54 | Another program on the PC could use the microphone; Windows shows that in its own settings |
| Sound heard while waiting leaks | A separate process without any network compares and forgets it. It passes nothing on before the phrase, writes no file and no log | T-51, T-53 | The block works inside Python. The sound library and the TensorFlow Lite library are compiled code, so connections of the process were also recorded |
| The phrase is heard by mistake, and speech goes online | Trained against similar phrases. The popup and the red line appear at once. The popup closes after a short quiet time. Sensitivity can be lowered | T-52, T-61 | A television or another person can say something close enough. Use Mute in private talks |
| Another person says the phrase | Actions still ask on the screen. Private answers are not read aloud. The vault locks while waiting, unless the user chose otherwise | T-30, T-36, T-52 | ULTRON does not know whose voice it hears. With an open vault, a person in the room can ask about saved memory |
| A recording plays the phrase and then a command | The same: nothing sensitive happens without a click on the screen | T-36 | General questions would be answered |
| The microphone stays open after sleep, a lock or a crash | Sleep and locking close it. A crash of ULTRON ends the listening process | T-51, T-55 | Not tested on a real Windows PC yet |
| Hidden watching of the screen | No screen capture without drawing a box | T-35 | None known |
| A theme file tries to run code or load something | Themes hold only checked colours, font names and choices | T-59 | None known |
| Pilot does something unwanted | Listed actions only, full plan shown, frozen, limits, Stop, sensitive steps ask again | T-39 | A website or app that was opened behaves as it always does |
| Sudden removal of the drive | Full flushing, rollback journal, atomic file replacement, backups | T-08, T-43 | The drive itself can fail. Keep a backup elsewhere |
| A weak point in a library | Locked versions with fingerprints, advisory check | T-46 | New advisories after the release |

## Open advisory

CVE-2026-137940 concerns Pillow's ImageMath. ULTRON does not use ImageMath, and the Windows package leaves out its compiled part. There was no fixed version on 27 December 2026.

## Not covered

ULTRON does not protect against a stolen, unlocked PC, against people who can read the screen, or against the user's cloud provider.
