# Requirements and their tests

Written by `tools/report_tests.py`. "pass" means passed on Linux or with Windows files under Wine, "partly" that the most important part is still open; limits are in the [test report](../testing/TEST_REPORT.md).

104 of 119 requirements have at least one test that passed.

| ID | Requirement | Milestone | Tests |
|---|---|---|---|
| P-01 | Portable Windows app that runs from a USB drive, not a bootable system | M11 | T-02 pass, T-44 partly |
| P-02 | Windows 10 and 11, subject to compatibility checks | M11, M12 | T-44 partly |
| P-03 | Independent of JARVIS: no shared memory or automatic communication | M1 onward | T-48 pass |
| P-04 | Combines local and cloud AI | M3–M5 | T-18 NOT RUN, T-21 pass, T-26 pass |
| P-05 | Normal use needs no administrator rights | M1 onward | T-05 partly |
| P-06 | Portable paths | M1 | T-02 pass |
| P-07 | Verify the real machine and usable capacity before making claims | M3, M11 | T-18 NOT RUN, T-19 NOT RUN |
| C-01 | Natural language, with no rigid command syntax | M5 | T-28 partly |
| C-02 | Keeps context and follows follow-up instructions | M5 | T-28 partly |
| C-03 | Always says “Sir” in text, voice, notifications and every other user-facing message | M1 onward | T-14 pass |
| C-04 | Offers useful ideas, suggestions and alternatives when appropriate | M5 | T-28 partly |
| C-05 | Politely corrects mistakes in reasoning, code or plans, and explains why | M5 | T-28 partly |
| C-06 | Warns about risks and asks clarifying questions when needed | M5 | T-28 partly |
| C-07 | Separates facts, assumptions and uncertainty, and never pretends to know | M5 | T-28 partly |
| C-08 | Never says an action succeeded when it failed | M5, M9 | T-29 pass |
| C-09 | Reviews code and finds mistakes on request | M5 | T-28 partly |
| L-01 | llama.cpp or a validated alternative, with GGUF models, CPU first | M3 | T-18 NOT RUN |
| L-02 | Finds models automatically and keeps them replaceable | M3, M11 | T-15 pass, T-17 pass |
| L-03 | Loads only when needed, unloads, adjustable context, low-memory behaviour | M3 | T-15 pass, T-16 pass |
| L-04 | Watches resource use | M3 | T-13 pass, T-45 partly |
| L-05 | Benchmarks a 3B–4B quantized model first, and 7B only if measurements justify it | M3 | T-18 NOT RUN |
| L-06 | Measures RAM, CPU, load time, first-token delay, tokens per second and quality, with USB speed measured separately | M3, M11 | T-18 NOT RUN, T-19 NOT RUN |
| L-07 | Makes no performance claim without repeatable measurements on the target PC | M3 onward | T-18 NOT RUN, T-49 done |
| L-08 | Records each model’s source, version, licence and redistribution terms, and bundles weights only if allowed | M3, M13 | T-46 done |
| L-09 | Treats model files as untrusted | M3 | T-17 pass |
| K-01 | Provider-independent adapters | M4 | T-21 pass |
| K-02 | Credentials protected, never hardcoded and never logged | M4 | T-04 pass, T-25 pass |
| K-03 | Timeouts, retries, rate limits and cancellation | M4 | T-21 pass, T-22 pass, T-23 pass |
| K-04 | Usage and cost reporting where available | M4 | T-24 pass |
| K-05 | Local AI mode makes no cloud request, enforced at the network boundary | M1, M4 | T-20 pass |
| K-06 | Cloud AI mode uses the provider that the user selected and approved | M4 | T-21 pass, T-26 pass |
| K-07 | Automatic mode picks a permitted engine from your settings and privacy rules | M5 | T-26 pass |
| K-08 | Fallback between engines, with cancellation | M5 | T-23 pass, T-26 pass |
| K-09 | Every mode has clear activation, status, permission and shutdown controls, and the active mode is always visible | M2 onward | T-13 pass, T-36 pass |
| K-10 | Standard mode for normal text conversation | M5 | T-28 partly |
| E-01 | Persistent memory only with your approval | M6 | T-30 pass |
| E-02 | Review, edit and delete controls for history and memory | M6 | T-30 pass |
| E-03 | Safe reading of PDF, DOCX and TXT files | M6 | T-31 pass |
| E-04 | Local search and retrieval | M6 | T-32 pass |
| E-05 | Answers from documents carry citations | M6 | T-32 pass |
| E-06 | Private documents and memory never go to the cloud without explicit consent | M5, M6 | T-26 pass, T-27 pass |
| E-07 | Conversation history | M6 | T-30 pass |
| V-01 | Online speech recognition and speech output in the first scope | M7 | T-21 pass, T-33 pass |
| V-02 | Voice Mode is OFF by default and at every start. OFF means no microphone access and no wake-word monitoring: the listening process does not run | M7 | T-33 pass, T-51 pass |
| V-03 | Voice starts only after an explicit action: Hands-Free for Voice Mode, or the microphone button for one conversation | M7 | T-33 pass, T-51 pass |
| V-04 | Visible listening indicator | M7 | T-33 pass |
| V-05 | Turning voice off, muting, locking the PC or sleep closes the microphone immediately | M7 | T-34 pass, T-54 pass, T-55 partly |
| V-06 | Understands images you upload | M8 | T-35 pass |
| V-07 | Uses screenshots or screen input only when you share them, and shows that vision is active | M8 | T-35 pass |
| V-08 | No hidden microphone use, screen capture or recording. Sound heard before the phrase is never sent, saved or shown | M7, M8 | T-33 pass, T-35 pass, T-51 pass, T-53 pass |
| V-09 | While Voice Mode waits, only a small, still bar and a tray icon are shown: no assistant window and no animation | M14 | T-52 pass |
| V-10 | The exact phrase “Hey, ULTRON” is recognised on this PC, without the internet | M14 | T-53 pass, T-60 pass, T-61 pass |
| V-11 | After the phrase the assistant popup opens and ULTRON listens, answers and waits for a follow-up question | M14 | T-52 pass |
| V-12 | After goodbye or the chosen quiet time the popup closes and ULTRON waits for the phrase again | M14 | T-52 pass |
| V-13 | Microphone state, Mute and Stop are visible and one click away in every state of Voice Mode | M14 | T-54 pass |
| V-14 | No sound goes online for wake-word detection. Only speech after the phrase may use the approved online voice service | M14 | T-51 pass, T-53 pass |
| V-15 | In Local AI mode the phrase opens the popup for typing, and no speech goes online at all | M14 | T-53 pass |
| V-16 | Wake-word engines are chosen by measured misses, false alarms, noise, processor and memory use, licence and privacy | M14 | T-58 pass, T-60 pass, T-61 pass, T-62 done |
| A-01 | Opens approved apps, files, folders and websites from natural language | M9 | T-36 pass, T-37 pass |
| A-02 | Finds files on request, such as the latest database backup | M9 | T-37 pass |
| A-03 | Opens a site and runs a search, such as YouTube | M9 | T-36 pass |
| A-04 | Fixed flow: interpret, validate target, check permission, assess risk, confirm, execute, verify, report to Sir | M9 | T-29 pass, T-36 pass |
| A-05 | Clearly identified ordinary targets may open directly under your settings | M9 | T-36 pass |
| A-06 | Specific confirmation for unknown programs, downloads, installs, terminal commands, destructive changes, privileged operations and system settings | M9 | T-36 pass, T-37 pass |
| A-07 | No unrestricted terminal, file changes or automation | M9 | T-36 pass, T-38 pass |
| A-08 | Pilot runs controlled multi-step workflows that you approved | M9 | T-39 pass |
| A-09 | Pilot stays disabled until its security tests pass | M9 | T-38 pass, T-39 pass |
| A-10 | Pilot can be cancelled, and each action is verified | M9 | T-39 pass |
| A-11 | Audit records for sensitive actions, without secrets | M9, M10 | T-40 pass |
| U-01 | Floating, movable and resizable window | M2 | T-09 pass |
| U-02 | The default theme follows the user's reference image: near black with a red glow, orange-red typewriter headings, thin framed panels with two lit corners | M2 | T-12 pass, T-59 pass |
| U-03 | A glowing particle core inside instrument rings, as in the reference image, made with original drawings | M2 | T-10 pass, T-59 pass |
| U-04 | Transcript left, status right, command input at the bottom | M2 | T-09 pass |
| U-05 | Shows identity, online state, CPU, RAM, active model, engine, provider, voice, runtime information, mode and privacy | M2, M3 | T-13 pass |
| U-06 | Settings, permissions and shutdown controls | M2 | T-01 pass, T-36 pass |
| U-07 | Balanced transitions, with no excessive flashing or constant pulsing | M2 | T-10 pass, T-11 pass |
| U-08 | Readable type, accessible contrast and reduced-motion support | M2 | T-11 pass, T-12 pass |
| U-09 | Original design with no copied assets or layout | M2, M13 | T-46 done |
| U-10 | The look can be changed through theme files that hold colours, fonts and simple choices, and never code | M14 | T-59 pass |
| U-11 | Every theme is checked: text contrast of at least 4.5 to 1, or the theme is refused | M14 | T-12 pass, T-59 pass |
| U-12 | The Crimson Reactor theme stays available but is no longer the default | M14 | T-59 pass |
| X-01 | Established, reviewed cryptography only, never custom | M4, M10 | T-06 pass, T-41 pass |
| X-02 | Authenticated encryption and Argon2id password derivation | M4, M10 | T-41 pass |
| X-03 | Encrypted private storage | M10 | T-25 pass, T-41 pass |
| X-04 | Checks file types, and treats documents, models and external content as untrusted | M3, M6, M9 | T-17 pass, T-31 pass, T-38 pass |
| X-05 | Integrity checks, backup and tested recovery | M10 | T-08 pass, T-42 pass |
| X-06 | Safe shutdown and safe-eject guidance | M1, M10, M11 | T-01 pass, T-43 pass |
| X-07 | Never promises zero Windows traces | M13 | T-47 pass |
| X-08 | Audit events without secrets or unneeded private content | M10 | T-04 pass, T-40 pass |
| G-01 | No USB formatting, partitioning, copying, encryption or file creation without specific approval | 6, 13 | T-49 done |
| G-02 | No software installs, Windows settings, registry or service changes without specific approval | 6, 13 | T-49 done |
| G-03 | No changes to existing folders or projects without specific approval | 6, 13 | T-49 done |
| G-04 | No GitHub push or public release without explicit approval | 6, 13 | T-49 done |
| G-05 | Before any device operation: state target, action, consequences, backup and rollback, then ask | 6, 14 | T-49 done |
| G-06 | Milestone approval is not device approval | 6, 14 | T-49 done |
| G-07 | Report PASS, FAIL or BLOCKED for every milestone, list tests NOT RUN, then stop for approval | 7, 13 | T-49 done |
| G-08 | Never invent tests, benchmarks, compatibility or progress | 7, 13 | T-49 done |
| N-01 | Launcher, lifecycle, configuration, diagnostics, logging and error handling | M1 | T-01 pass, T-03 pass, T-04 pass |
| N-02 | Typed internal interfaces | M1 | T-06 pass |
| N-03 | SQLite with managed schema versions | M1, M6 | T-07 pass, T-08 pass |
| N-04 | Unit, integration, interface, end-to-end, security and regression tests with pytest | M1 onward | T-50 done |
| N-05 | Ruff and a type checker | M1 | T-06 pass |
| N-06 | Validated portable packaging | M11 | T-44 partly |
| N-07 | GitHub Actions for repeatable checks, once pushing is approved | M13, or earlier by D2 | T-50 done |
| N-08 | Checks compatibility, maintenance, advisories and licences before pinning, and avoids unneeded packages | M1 onward | T-46 done |
| DOC-01 | Complete, equivalent English and Bangla manuals with matching warnings | M13 | T-47 pass |
| DOC-02 | Manuals cover all listed topics, from USB preparation to FAQ | M13 | T-47 pass |
| DOC-03 | Developer, security, privacy, testing, build and release documents | M13 | T-47 pass |
| DOC-04 | Real product screenshots only, with planned features clearly labelled | M13 | T-47 pass |
| DOC-05 | Clean public repository, separate from private runtime data | M13 | T-46 done |
| DOC-06 | Compare MIT, Apache-2.0 and GPL-3.0, with your final decision | M13 | T-46 done |
| DOC-07 | No keys, private data, logs, databases, vault data or unlicensed assets in the repository | M13 | T-46 done |
| DOC-08 | Name and trademark review | M13 | T-46 done |
| DOC-09 | Separate approvals for technical readiness, repository contents and publication | M13 | T-49 done |
| S-01 | Text inside documents, images and web pages can never start an action | M1 | T-38 pass |
| S-02 | Every piece of data carries a privacy level based on where it came from | M1 | T-26 pass |
| S-03 | Vault core built before the first API key is stored | M1 | T-25 pass, T-41 pass |
| S-04 | A printed recovery key | M1 | T-41 pass, T-42 pass |
| S-06 | A cost cap that blocks further cloud use when reached | M4 | T-22 pass, T-24 pass |
