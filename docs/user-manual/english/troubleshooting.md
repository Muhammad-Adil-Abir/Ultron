# ULTRON troubleshooting guide

Version 1.1.0 release candidate 1

<!-- section: start -->
## 1. ULTRON does not start

| What you see | What to do |
|---|---|
| "Windows protected your PC" | The program is not signed. Compare the ZIP with `SHA256SUMS.txt`. If it matches, choose **More info**, then **Run anyway**. |
| "Smart App Control blocked an app" | This PC accepts only signed programs. ULTRON cannot run on it yet. |
| "Some of my files are missing or blocked" | Extract the ZIP again. If your antivirus removed a file, see section 2. |
| "I am already running" | Look for the open window in the taskbar. If there is none, wait ten seconds and try again. |
| "I cannot use my own folder" | The drive is full, write-protected, or was removed. Do not run ULTRON from inside the ZIP file. |
| Nothing happens | Wait a minute on a slow USB drive. Then look in `ULTRON\data\logs`. |

> **Warning:** Do not start ULTRON as administrator. It does not need these rights, and a mistake could then do more damage.

<!-- section: antivirus -->
## 2. The antivirus reports a file

New, unsigned programs are sometimes reported by mistake. First compare the ZIP with `SHA256SUMS.txt`. If it matches, send the file to your antivirus maker as a false report. If it does not match, delete it and download it again.

> **Warning:** Do not switch your antivirus off.

<!-- section: vault -->
## 3. The vault

| What you see | What to do |
|---|---|
| "That password did not open the vault" | Check Caps Lock and the keyboard language. |
| "Too many wrong passwords" | Wait for the time shown, then try again. |
| You forgot the password | Press **I forgot my password** and type your recovery key. |
| "The vault file is damaged" | Restore your newest backup in **Settings**, **Backup**. |
| "The record of actions was changed outside ULTRON" | Someone or something changed the database. Run the program check, and restore a backup if you did not do it. |

> **Warning:** Without the password and without the recovery key, the vault cannot be opened by anyone.

<!-- section: local -->
## 4. Local AI

| What you see | What to do |
|---|---|
| "No local model is ready" | Add a model in **Settings**, **AI models**, and approve it. |
| "There is not enough free memory" | Close other programs, make the context smaller, or choose a smaller model. |
| "This file changed after it was approved" | The model file is not the one you approved. Delete it and download it again. |
| "The local model could not be loaded" | The file may be damaged or too new for this engine. Try the recommended model. Processors without AVX2 are not supported. |
| Very slow answers | Copy ULTRON to the PC's own drive, close other programs, and run the speed test. Plug in a laptop. |
| Poor answers | The starter model is very small. Use the recommended model or cloud AI. |

<!-- section: cloud -->
## 5. Cloud AI

| What you see | What to do |
|---|---|
| The key was not accepted | Copy the whole key again. Check on the provider's website that it is active. |
| The limit was reached | Free plans have daily limits. Wait, use another provider, or use the local AI. |
| The monthly limit was reached | Raise it in **Settings**, **Cloud**, or continue with the local AI. |
| The model was not found | Press **Test and list models** and choose another one. Providers retire models. |
| No connection | Check the internet. A company network may block the provider. |

<!-- section: voice -->
## 6. Voice

| What you see | What to do |
|---|---|
| "I could not open the microphone" | In Windows, open Settings, Privacy and security, Microphone, and allow desktop apps. |
| The small bar says "I cannot hear yet" | The microphone is missing, in use or not allowed. Check it as above. ULTRON keeps trying by itself. |
| "Hey, ULTRON" does nothing | Look at the bar: it must say **Microphone on**. Then use **Test the phrase** in **Settings**, **Voice**, and choose **Easily** if needed. |
| The popup opens by mistake | Choose **Careful** in **Settings**, **Voice**, or press **Mute**. |
| The popup opens, but only for typing | You are in Local AI mode, the vault is locked, or there is no key for speech. The popup says which. |
| "Voice Mode stopped, Sir" | Start ULTRON again. If it comes back, run the program check in **Settings**, **Security**. |
| ULTRON does not hear you | Choose the right microphone in **Settings**, **Voice**. Speak closer to it. |
| ULTRON does not speak | Check the speaker in **Settings**, **Voice**. Private answers are never read aloud. |
| Bangla is not spoken | Choose Google Gemini as the speech output. Not every provider has a Bangla voice. |

<!-- section: documents -->
## 7. Documents and pictures

| What you see | What to do |
|---|---|
| "I found no text" | The PDF is a scan. Share its pages as pictures. |
| "Protected by a password" | Save a copy without a password and use that. |
| "This is not a normal Word document" | Save it again as `.docx` in Word. |
| "That file took too long to read" | Split it into smaller parts. |

<!-- section: commands -->
## 8. Commands

| What you see | What to do |
|---|---|
| "I do not know that name yet" | Press **Link**, and choose the program, folder or website. |
| "I may only search folders that you have approved" | Press **Choose a folder**. |
| "I started it, but I have not seen its window yet" | Look at the taskbar. Some programs open slowly. |
| Pilot is locked | This build has no recorded Pilot safety tests. Use an official package. |

<!-- section: recover -->
## 9. After a crash or a pulled-out drive

1. Start ULTRON and unlock the vault. It checks its database after a sudden stop.
2. If it says the database is damaged, open **Settings**, **Backup**, and restore the newest backup.
3. If Windows wants to repair the drive, copy the `ULTRON` folder to the PC first.

> **Warning:** Do not delete the `recovery` folder. It holds your backups and the data that was replaced during a restore.

<!-- section: help -->
## 10. Ask for help

Open **Settings**, **About**, and press **Show** and **Copy**. These facts contain no conversation, document, key or personal folder name.

> **Warning:** Never send anyone your vault password, recovery key, cloud keys, or the `vault` and `data` folders.
