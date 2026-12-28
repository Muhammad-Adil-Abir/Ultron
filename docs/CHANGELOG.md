# Changelog

## 1.1.0rc1, 27 December 2026

### Added
- Voice Mode: press Hands-Free, say “Hey, ULTRON”, talk, and it goes back to waiting. The phrase is found on this PC, in a separate process without any network
- A small still bar and a tray icon while ULTRON waits, and a popup after the phrase
- Mute, Turn off, and a microphone sign in every state. Sleep and a locked PC close the microphone
- A test of the phrase, its sensitivity, the quiet time and the vault rule in Settings, Voice
- Themes: a choice in Settings, and own theme files in `data/themes`, checked for readable text

### Changed
- New default theme, Neural Interface, made after a reference picture. Crimson Reactor is still there as a choice
- The microphone button and Ctrl+M mean “talk now”; Hands-Free means Voice Mode
- The AI mode is chosen under the name at the top left, or with Ctrl+1, 2 and 3. Other functions are in the menu button

### Known limits
- The phrase was tested with computer voices and recordings, not yet with real people and microphones

## 1.0.0rc1, 27 December 2026

First release candidate.

### Added
- Local AI with llama.cpp: approved models only, checked downloads, vision add-on, speed test
- Cloud AI with Groq, Google Gemini, OpenAI and Anthropic, with a monthly cost limit
- Automatic routing by privacy, with an exact preview before private content is sent
- Documents (PDF, Word, text) with sources, and pictures and screen areas on request
- Voice, off until it is switched on
- Desktop actions with permissions, warnings and checked results
- Pilot plans that are approved as a whole and cannot grow
- Encrypted vault, memory, history, record of actions, backup and restore
- Crimson Reactor interface with a compact window, reduced movement and text up to 200%
- English and Bangla manuals

### Known limits
- Not signed, and not yet tested on a real Windows PC
- Cloud providers were tested with a simulator only, because no keys were available
