# Privacy notes

ULTRON sends nothing to its makers. It has no telemetry, no account and no automatic update check.

## What can leave the PC

| When | What | To whom |
|---|---|---|
| Cloud AI answers a question | The question, recent general messages of the same conversation, ULTRON's instructions | The provider you chose |
| You approve the consent window | Exactly what the window shows | The provider you chose |
| Memory is marked "may go online" and you allowed it in Settings | That memory | The provider you chose |
| Voice Mode waits for "Hey, ULTRON" | Nothing | Nobody |
| You talk after the phrase, or after pressing the microphone button | The sound of your sentences, and the text ULTRON reads aloud | Your speech provider |
| You download a model | The request for that file | Hugging Face |
| You open a website or web search | What your browser sends | That website |

In Local AI mode, no question, memory or speech can leave the PC. The phrase still works there, and opens the popup for typing.

While it waits, a separate part of ULTRON compares the sound from the microphone with the phrase. It keeps about two seconds in memory as numbers, has no network access, and writes nothing to the drive. ULTRON never records speech to a file.

Each provider has its own rules. ULTRON shows a short summary in Settings, Cloud, checked on 27 December 2026. Some free plans may use content to improve products. ULTRON sends only general questions to such a plan and refuses private content there.

## What stays in the ULTRON folder

Conversations, memory, document text, permissions and the record of actions, all encrypted. Settings, model files and the technical log are not encrypted. The log contains no questions, answers, documents or keys, and is deleted after 14 days.

Without a vault, nothing of this is kept after ULTRON closes.

## What Windows keeps

Windows and antivirus programs may record that a drive was connected, that ULTRON ran and which files it opened. ULTRON cannot prevent or remove that, and does not claim to.

## Delete everything

Delete single items in Memory, Conversations and Documents. Delete the `ULTRON` folder to remove everything. Also delete backups that you keep elsewhere, and any data at your cloud provider.
