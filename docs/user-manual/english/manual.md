# ULTRON user manual

Version 1.1.0 release candidate 1, for Windows 10 and Windows 11 (64-bit)

<!-- section: what -->
## 1. What ULTRON is

ULTRON is a personal AI assistant that lives in one folder. You can keep that folder on your PC or on a USB drive. You type or speak, and ULTRON answers, reads your documents, looks at pictures you share, and opens apps, files and websites after you approve.

ULTRON can think in two ways:

- **Local AI** runs on your own PC. Nothing you type goes online.
- **Cloud AI** uses a provider such as Groq, Google, OpenAI or Anthropic. It is faster and smarter, and it needs internet and a key from that provider.

ULTRON does not delete, move or rename your files, run terminal commands, install programs, send messages or make payments. These are left out on purpose, because a mistake could not be undone.

> **Note:** AI answers can be wrong. Please check anything important, above all about health, law, money and safety.

<!-- section: need -->
## 2. What you need

| | Minimum | Recommended |
|---|---|---|
| Windows | Windows 10 version 1809, 64-bit | Windows 11 |
| Processor | 4 cores with AVX2 (most PCs since 2015) | 6 cores or more |
| Memory | 8 GB | 16 GB |
| Free space | 1 GB, plus the model | 10 GB |
| USB drive, if used | USB 3.0 | USB 3.2 SSD |

A normal USB stick works, but a 2.7 GB model can take a minute or more to load from it.

<!-- section: install -->
## 3. Put ULTRON on your PC or USB drive

1. Download `ULTRON-1.1.0rc1-windows-x64.zip`. If you also want the small starter model, download `ULTRON-1.1.0rc1-starter-model.zip`.
2. Extract the ZIP. You get one folder named `ULTRON`. Extract the starter model in the same place, so that both `ULTRON` folders join.
3. Move the `ULTRON` folder where you want it, for example `D:\ULTRON` or the USB drive.
4. Open `ULTRON.exe`.

Nothing is installed, and no administrator rights are needed.

> **Warning:** Windows may show "Windows protected your PC", because this version is not signed by a known publisher. Before you choose **More info** and **Run anyway**, compare the ZIP with `SHA256SUMS.txt`. If the numbers differ, do not open it.

To compare the numbers, open PowerShell in the download folder and type `Get-FileHash .\ULTRON-1.1.0rc1-windows-x64.zip`.

> **Warning:** On some new PCs, Smart App Control blocks unsigned programs completely. ULTRON cannot run there until it is signed. Please do not switch off your PC's protection just for ULTRON.

<!-- section: first -->
## 4. The first start

ULTRON offers to create a **vault**. The vault encrypts your conversations, memory, documents and cloud keys.

![Creating the vault](../images/vault.png)

1. Choose a password of at least 10 characters. Four unrelated words are easy to remember.
2. Press **Create vault**.
3. ULTRON shows a **recovery key**. Write it on paper.

> **Warning:** The recovery key is shown only once. If you lose both the password and the recovery key, nobody can open your vault, not even the makers of ULTRON. Keep the paper away from the USB drive.

You may also choose **Continue without a vault**. ULTRON then works, but forgets everything when it closes and cannot store cloud keys.

<!-- section: window -->
## 5. The window

![The main window](../images/main.png)

- **Top left:** the name, and under it the AI mode. Click the mode to change it. The line below says what may go online.
- **Top right:** the time, and four buttons: Settings, Menu, compact window, and close.
- **Transcript:** your conversation.
- **Centre:** the core. Its light and movement show what ULTRON is doing, and the word below says it: Standby, Listening, Thinking, Speaking, Working or Needs approval.
- **System:** real readings from your PC. **More readings** shows the engine, the provider, costs and the vault.
- **Now:** the current task.
- **Bottom:** the command bar. The microphone button lets you talk at once. The picture button attaches a file, shares a part of the screen or asks your documents.

Above the command bar you switch Hands-Free, Vision and Pilot on or off. The Escape key and the **Stop** button stop whatever ULTRON is doing.

**Menu** holds the other parts: new conversation, Conversations, Memory, Documents, Permissions, the vault, Minimise and Shut down safely.

The third button at the top right switches to the **compact window**.

![The compact window](../images/compact.png)

### Change the look

Open **Settings**, **General**, **Theme**. Two themes come with ULTRON: **Neural Interface**, the default, and **Crimson Reactor**.

![The Crimson Reactor theme](../images/crimson.png)

You can add your own. Make a text file such as `ocean.json` in the folder `ULTRON\data\themes`, and write only what should differ:

```
{
 "name": "Ocean",
 "based_on": "neural",
 "accent": "#0B5A8C",
 "bright": "#35B6FF",
 "accent_text": "#6CC8FF",
 "corner": "#7AD0FF"
}
```

ULTRON refuses a theme if its text would be hard to read. It then says so in Settings.

<!-- section: local -->
## 6. Add a local AI model

Open **Settings**, then **AI models**.

![AI models](../images/models.png)

1. Under **Get a model**, choose **Qwen3.5 4B** and press **Download**. It is 2.7 GB. You can stop and continue later.
2. ULTRON compares the file with its published fingerprint and refuses it if anything differs.
3. When it is ready, ULTRON uses it for Local AI and for private content.

The **starter model** is very small. It proves that everything works, but its answers are often wrong. Please use the recommended model for real questions.

To use a model you already have, press **Add a model file** and choose a `.gguf` file, then **Approve** it. Only approved models can run. To let the local model see pictures, also download its **vision add-on**.

The **speed test** measures the model on your own PC and suggests the best thread setting.

<!-- section: cloud -->
## 7. Add cloud AI

Cloud AI is optional. Open **Settings**, then **Cloud**.

![Cloud settings](../images/cloud.png)

1. Choose a provider. The page shows where to create a key and what the provider says about your data.
2. Paste the key and tick **This key is on a free plan** if that is true.
3. Press **Save key**, then **Test and list models**.

Provider names, prices and rules change often. The ones in this version were checked on 27 December 2026.

| Setting | What it does |
|---|---|
| Monthly limit | ULTRON stops using paid plans before this amount is reached. 0 means free plans only. |
| Second provider | Used in Automatic mode when the main one fails, for general questions only. |
| Personal content may go online | Covers memory marked "may go online". Documents and pictures always ask. |

> **Warning:** The cost in ULTRON is its own calculation. Your provider's bill is final. Please also set a limit on the provider's website.

> **Warning:** Never share your key. If you think someone has seen it, cancel it on the provider's website.

<!-- section: modes -->
## 8. Choose where ULTRON thinks

| Mode | General questions | Documents, pictures, private follow-ups |
|---|---|---|
| Local AI | On this PC | On this PC |
| Cloud AI | Online | ULTRON shows exactly what would be sent, and asks every time |
| Automatic | Online when a key is ready, otherwise on this PC | On this PC when a local model is ready, otherwise ULTRON asks |

![ULTRON asks before sending](../images/consent.png)

In **Local AI** mode ULTRON makes no AI request over the internet. Understanding speech needs the internet, so your spoken questions are not used in this mode. “Hey, ULTRON” still opens the popup, and you type.

An answer about private content is marked **Private**, and so are the questions that follow it. Start a new conversation to talk about something else.

> **Warning:** Please do not type passwords or card numbers. ULTRON refuses to give text that looks like a password or key to any AI, but it cannot recognise every secret.

<!-- section: talk -->
## 9. Ask questions

Type in the command bar and press Enter. You can write in English, Bangla or Bangla with English letters. The menus are in English.

![An answer from the local AI](../images/answer.png)

- Under an answer you may see **Copy**, **Ask the cloud instead** or **Use the local AI**.
- The Up key brings back your earlier messages.
- **New conversation** (in the menu, or Ctrl+N) starts fresh.
- ULTRON calls you Sir. You can change this in **Settings**, **General**.

Local models of this size are good in English and limited in Bangla. For good Bangla, use cloud AI.

<!-- section: documents -->
## 10. Documents and pictures

**Ask about a file:** press the picture button and choose **Attach a file or picture**, or drop the file on the window. ULTRON reads PDF, Word (.docx), text and code files. Long files are added to your documents, so that ULTRON can find the right passages.

**Ask your documents:** press the picture button, choose **Ask my documents**, add files once, then choose one and ask. Every answer has a **Sources** button that shows the passages and page numbers ULTRON used.

![An answer with its source](../images/sources.png)

**Share a part of the screen:** press **Vision mode**, and drag a box. ULTRON takes one picture and shows it to you first.

> **Note:** ULTRON never watches your screen. It sees only the picture you approved.

Scanned PDFs contain pictures, not text. Share those pages as pictures instead. Old `.doc` files must first be saved as `.docx`.

<!-- section: voice -->
## 11. Voice

Voice is **off** until you switch it on, and it is always off when ULTRON starts. There are two ways to talk.

| | Talk now | Hands-Free (Voice Mode) |
|---|---|---|
| Switch on | Microphone button in the command bar, or Ctrl+M | **Hands-Free**, or Ctrl+Shift+M |
| Starts to listen | At once | After you say “Hey, ULTRON” |
| Ends | After 5 quiet minutes, or when you stop it | Only when you turn it off |

Answers to speech need the internet and a key from a provider with speech, such as Groq.

### Voice Mode

1. Press **Hands-Free**. The window goes away, and a small bar stays in the corner of the screen.

   ![The small bar while ULTRON waits](../images/waiting.png)

2. Say **“Hey, ULTRON”**. The popup opens and the core moves.

   ![The popup after the phrase](../images/popup.png)

3. Ask your question. You can say it at once, or wait for the popup.
4. ULTRON answers, and listens a little longer for your next question.
5. Say **“Goodbye”**, or stay quiet for 15 seconds. The popup closes, and ULTRON waits for the phrase again.

**Always check the microphone sign.** The small bar says **Microphone on** or **Microphone off**. In the popup and in the main window, a red line does the same. Each of them has these buttons:

- **Mute** closes the microphone until you press it again.
- **Stop** or **Turn off** ends Voice Mode. You can also say “Stop listening”.

Good to know:

- While ULTRON waits, sound stays on your PC. A separate part of ULTRON without any network compares it with the phrase and forgets it. Nothing is recorded, sent or saved.
- After the phrase, ULTRON finds speech on your PC and sends only that part to your speech provider.
- In **Local AI** mode the phrase still works, but your speech is not sent anywhere. The popup opens and you type.
- If the vault has locked itself, the popup asks you to unlock it first. **Settings**, **Voice** can keep the vault open while Voice Mode is on.
- The microphone closes while the PC sleeps or is locked. Afterwards ULTRON waits for the phrase again.
- While ULTRON speaks, it does not listen. To interrupt it, press **Stop** or Escape.
- Private answers are shown on the screen and never read aloud.

### If ULTRON hears its name too often, or not at all

![Voice settings](../images/voice.png)

Open **Settings**, **Voice**. **Test the phrase** shows how sure ULTRON is while you speak. Choose **Careful** if the popup opens by mistake, or **Easily** if you have to repeat the phrase.

> **Warning:** After the phrase, what you say goes to the provider you chose. People near you may be heard as well. Please ask them first, and press **Mute** during private talks. A television or a similar phrase can open the popup by mistake.

> **Warning:** ULTRON does not know whose voice it hears. Anyone in the room can say the phrase. Lock the vault with Ctrl+L before you leave.

<!-- section: commands -->
## 12. Commands for your PC

| Say or type | What happens |
|---|---|
| Open Notepad | Opens the app |
| Open github.com | Opens the website in your browser |
| Open YouTube and search Python tutorial | Searches on that site |
| Open D:\Projects | Opens the folder |
| Find my latest database backup | Searches the folders you allowed, and opens nothing |
| Close Notepad | Asks the app to close, as the X button does |
| Open Bluetooth settings | Opens that page of Windows settings and changes nothing |
| Show system status | Shows processor, memory and mode |
| ক্রোম খোলো | Opens Chrome |

The first time, ULTRON shows the real program or address and asks.

![ULTRON asks before opening an app](../images/confirm.png)

Tick **Remember this** to allow it from now on. Programs, scripts, documents with macros and unusual web addresses are different: ULTRON warns you and asks **every time**.

![A warning about a risky file](../images/risky.png)

> **Warning:** If ULTRON shows a warning about a file and you do not know where it came from, choose **Do not do it**.

**Teach ULTRON a name:** type `open my Rawhide project`. ULTRON says it does not know the name and offers to link it to a folder, file or website.

All permissions are in **Permissions**, and you can remove any of them there. **Settings**, **Security**, **Record of actions** shows what was opened and when.

<!-- section: pilot -->
## 13. Pilot

Pilot runs a short plan of steps. Switch it on with the **Pilot mode** button, then type for example:

`Pilot: open Notepad, then open github.com, then search Google for Python`

![A Pilot plan](../images/pilot.png)

You see the full plan before anything runs. After you approve it, no step can be added. Pilot stops at the first problem, when you press **Stop**, or when the time limit is reached. Risky steps, such as closing an app, still ask one by one.

Pilot can open things, close apps and search the web. It cannot type, click, delete, install or change settings.

<!-- section: memory -->
## 14. Memory and conversations

Type `Remember that I prefer short answers`. ULTRON shows the sentence, and saves it only after you press **Remember**. It may also suggest something to remember. You can switch these suggestions off.

![Memory](../images/memory.png)

Type `What do you remember about me?` to see everything. In **Memory** you can edit or delete each item, and decide whether it may go online.

**Conversations** (in the menu, or Ctrl+H) finds, opens, renames and deletes old conversations. In **Settings**, **Security** you can stop saving them, or delete them automatically after some days.

> **Warning:** Deleting is permanent. An older backup may still contain what you deleted.

<!-- section: security -->
## 15. Privacy and security

![Security settings](../images/security.png)

- **The vault** uses strong, standard encryption (AES-256 with Argon2id). It locks itself after 10 quiet minutes, or at once with Ctrl+L.
- **The program check** compares ULTRON's files with the list made when it was built.
- **Documents** are read by a separate program that has no network access.
- **Text inside documents, web pages and pictures can never start an action.** Only you can.

> **Warning:** ULTRON cannot promise to leave no traces on a PC. Windows and antivirus programs may record that the drive was connected, that ULTRON ran, and which files were opened.

> **Warning:** Do not type your vault password on a PC you do not trust. Harmful software on that PC could read it.

The names and sizes of files in the ULTRON folder are visible to anyone who has the drive. Your settings and models are not encrypted. To protect everything, also use BitLocker on the drive.

<!-- section: backup -->
## 16. Backup and restore

![Backup settings](../images/backup.png)

**Back up now** writes one encrypted file with your conversations, memory, document index, cloud keys and settings. ULTRON reads the file back to be sure it is good. The newest seven are kept in `ULTRON\recovery\backups`.

> **Warning:** A backup on the same USB drive is lost with the drive. Use **Back up to another place** and keep one copy on a different device.

To restore, choose a backup and type the password that was set when it was made, or your recovery key. The backup is checked completely first. Your present data is moved aside, not deleted.

Models are not in the backup, because you can download them again. Your original document files are not in it either.

<!-- section: move -->
## 17. Move, update or remove ULTRON

**Move:** press **Shut down safely**, then copy or move the whole `ULTRON` folder. A different drive letter is no problem.

> **Warning:** Before you unplug a USB drive, press **Shut down safely** and then use **Eject** in Windows. Pulling it out while ULTRON writes can damage files.

**Update:**

1. Make a backup and shut ULTRON down.
2. Delete the old `app` and `engine` folders, `ULTRON.exe` and `MANIFEST.json`.
3. Extract the new version over the `ULTRON` folder.

Keep the folders `data`, `vault`, `models` and `recovery`. They hold everything that is yours.

**Remove:** delete the `ULTRON` folder. Nothing else was installed. Files deleted from a USB drive can sometimes be recovered with special tools, so keep your vault password strong.

<!-- section: keys -->
## 18. Keys and accessibility

| Key | Action |
|---|---|
| Enter | Send |
| Escape | Stop, or say no in a question window |
| Ctrl+N | New conversation |
| Ctrl+H | Conversations |
| Ctrl+M | Talk now, or stop talking |
| Ctrl+Shift+M | Hands-Free on or off |
| Ctrl+1, Ctrl+2, Ctrl+3 | Local AI, Cloud AI, Automatic |
| Ctrl+O | Attach a file |
| Ctrl+L | Lock or open the vault |
| Ctrl+K | Compact window |
| Ctrl+, | Settings |
| Ctrl+Q | Shut down safely |

Everything can be reached with the Tab key, and controls have names for screen readers. In **Settings**, **General** you can make text up to twice as large and keep the core still.

<!-- section: limits -->
## 19. Known limits

- The menus are in English. Conversation can be in Bangla.
- Local models can be wrong, above all about recent events. ULTRON has no live web search inside its answers.
- Apps from the Microsoft Store may not be found by name.
- Speech needs the internet. Only the phrase “Hey, ULTRON” is understood on the PC itself.
- The phrase works best in English pronunciation, near the microphone. ULTRON does not recognise single persons by their voice.
- Only one copy of ULTRON can run from one folder.
- ULTRON is independent. It shares no memory with any other assistant.

If something does not work, please open the [troubleshooting guide](troubleshooting.md).
