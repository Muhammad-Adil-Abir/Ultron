# ULTRON সমস্যা সমাধানের নির্দেশিকা

সংস্করণ 1.1.0 release candidate 1

ULTRON-এর বার্তা ইংরেজিতে দেখায়। তাই নিচের তালিকায় বার্তাগুলো ইংরেজিতে রাখা হয়েছে।

<!-- section: start -->
## ১. ULTRON চালু হচ্ছে না

| যা দেখছেন | যা করবেন |
|---|---|
| "Windows protected your PC" | প্রোগ্রামটিতে স্বাক্ষর নেই। ZIP ফাইলটি `SHA256SUMS.txt`-এর সঙ্গে মিলিয়ে দেখুন। মিললে **More info**, তারপর **Run anyway** চাপুন। |
| "Smart App Control blocked an app" | এই PC শুধু স্বাক্ষরিত প্রোগ্রাম চালায়। ULTRON এখানে এখনো চলবে না। |
| "Some of my files are missing or blocked" | ZIP আবার Extract করুন। Antivirus ফাইল সরিয়ে থাকলে ২ নম্বর অংশ দেখুন। |
| "I am already running" | Taskbar-এ খোলা উইন্ডোটি খুঁজুন। না পেলে দশ সেকেন্ড পর আবার চেষ্টা করুন। |
| "I cannot use my own folder" | ড্রাইভ ভরে গেছে, লেখা বন্ধ আছে, বা ড্রাইভ খুলে নেওয়া হয়েছে। ZIP ফাইলের ভেতর থেকে ULTRON চালাবেন না। |
| কিছুই হচ্ছে না | ধীর USB ড্রাইভে এক মিনিট অপেক্ষা করুন। তারপর `ULTRON\data\logs` দেখুন। |

> **সতর্কতা:** ULTRON-কে administrator হিসেবে চালাবেন না। এর দরকার নেই, আর তাতে কোনো ভুলের ক্ষতি বড় হতে পারে।

<!-- section: antivirus -->
## ২. Antivirus কোনো ফাইল নিয়ে সতর্ক করছে

নতুন ও স্বাক্ষরবিহীন প্রোগ্রামকে কখনো কখনো ভুল করে ক্ষতিকর বলা হয়। আগে ZIP ফাইলটি `SHA256SUMS.txt`-এর সঙ্গে মিলিয়ে দেখুন। মিললে ভুল সতর্কতা হিসেবে antivirus নির্মাতাকে জানান। না মিললে মুছে আবার ডাউনলোড করুন।

> **সতর্কতা:** Antivirus বন্ধ করবেন না।

<!-- section: vault -->
## ৩. Vault

| যা দেখছেন | যা করবেন |
|---|---|
| "That password did not open the vault" | Caps Lock ও কিবোর্ডের ভাষা দেখুন। |
| "Too many wrong passwords" | যত সময় দেখাচ্ছে তত অপেক্ষা করে আবার চেষ্টা করুন। |
| পাসওয়ার্ড ভুলে গেছেন | **I forgot my password** চেপে recovery key লিখুন। |
| "The vault file is damaged" | **Settings**, **Backup** থেকে সর্বশেষ backup ফিরিয়ে আনুন। |
| "The record of actions was changed outside ULTRON" | কেউ বা কিছু ডেটাবেস বদলেছে। Program check চালান, এবং আপনি নিজে না করে থাকলে backup ফিরিয়ে আনুন। |

> **সতর্কতা:** পাসওয়ার্ড ও recovery key দুটোই না থাকলে vault কেউ খুলতে পারবে না।

<!-- section: local -->
## ৪. Local AI

| যা দেখছেন | যা করবেন |
|---|---|
| "No local model is ready" | **Settings**, **AI models**-এ একটি মডেল যোগ করে অনুমোদন করুন। |
| "There is not enough free memory" | অন্য প্রোগ্রাম বন্ধ করুন, context ছোট করুন, বা ছোট মডেল নিন। |
| "This file changed after it was approved" | আপনি যে ফাইল অনুমোদন করেছিলেন এটি সেটি নয়। মুছে আবার ডাউনলোড করুন। |
| "The local model could not be loaded" | ফাইলটি নষ্ট, অথবা এই ইঞ্জিনের জন্য বেশি নতুন। প্রস্তাবিত মডেলটি চেষ্টা করুন। AVX2 ছাড়া প্রসেসরে চলে না। |
| উত্তর খুব ধীরে আসছে | ULTRON-কে PC-র নিজের ড্রাইভে কপি করুন, অন্য প্রোগ্রাম বন্ধ করুন এবং speed test চালান। ল্যাপটপ চার্জে লাগান। |
| উত্তর ভালো নয় | শুরুর মডেলটি খুব ছোট। প্রস্তাবিত মডেল বা cloud AI ব্যবহার করুন। |

<!-- section: cloud -->
## ৫. Cloud AI

| যা দেখছেন | যা করবেন |
|---|---|
| Key গ্রহণ হয়নি | পুরো key আবার কপি করুন। প্রতিষ্ঠানের ওয়েবসাইটে দেখুন সেটি চালু আছে কি না। |
| সীমা শেষ হয়ে গেছে | বিনা মূল্যের প্ল্যানে দৈনিক সীমা থাকে। অপেক্ষা করুন, অন্য প্রতিষ্ঠান বা local AI ব্যবহার করুন। |
| মাসের সীমা শেষ হয়ে গেছে | **Settings**, **Cloud**-এ সীমা বাড়ান, বা local AI দিয়ে চালিয়ে যান। |
| মডেল পাওয়া যায়নি | **Test and list models** চেপে অন্যটি বাছুন। প্রতিষ্ঠানগুলো পুরোনো মডেল তুলে নেয়। |
| সংযোগ নেই | ইন্টারনেট দেখুন। অফিসের নেটওয়ার্ক প্রতিষ্ঠানটিকে আটকাতে পারে। |

<!-- section: voice -->
## ৬. ভয়েস

| যা দেখছেন | যা করবেন |
|---|---|
| "I could not open the microphone" | Windows-এ Settings, Privacy and security, Microphone খুলে desktop app-এর অনুমতি দিন। |
| ছোট বারে লেখা "I cannot hear yet" | মাইক্রোফোন নেই, অন্য কেউ ব্যবহার করছে, বা অনুমতি নেই। ওপরের মতো দেখে নিন। ULTRON নিজে থেকেই চেষ্টা চালিয়ে যায়। |
| "Hey, ULTRON" বললে কিছু হয় না | বারে **Microphone on** লেখা থাকতে হবে। এরপর **Settings**, **Voice**-এ **Test the phrase** চাপুন, দরকার হলে **Easily** বাছুন। |
| ভুল করে popup খোলে | **Settings**, **Voice**-এ **Careful** বাছুন, বা **Mute** চাপুন। |
| popup খোলে, কিন্তু শুধু লেখা যায় | আপনি Local AI-তে আছেন, vault বন্ধ আছে, বা ভয়েসের key নেই। কোনটি, popup তা জানায়। |
| "Voice Mode stopped, Sir" | ULTRON আবার চালু করুন। আবার হলে **Settings**, **Security**-তে প্রোগ্রাম পরীক্ষা করুন। |
| ULTRON আপনার কথা শুনছে না | **Settings**, **Voice**-এ সঠিক মাইক্রোফোন বাছুন। কাছ থেকে কথা বলুন। |
| ULTRON কথা বলছে না | **Settings**, **Voice**-এ স্পিকার দেখুন। ব্যক্তিগত উত্তর কখনো পড়ে শোনানো হয় না। |
| বাংলা বলা হচ্ছে না | কথা বলার জন্য Google Gemini বাছুন। সব প্রতিষ্ঠানের বাংলা কণ্ঠ নেই। |

<!-- section: documents -->
## ৭. ডকুমেন্ট ও ছবি

| যা দেখছেন | যা করবেন |
|---|---|
| "I found no text" | PDF-টি স্ক্যান করা। পৃষ্ঠাগুলো ছবি হিসেবে দেখান। |
| "Protected by a password" | পাসওয়ার্ড ছাড়া একটি কপি সেভ করে সেটি ব্যবহার করুন। |
| "This is not a normal Word document" | Word-এ আবার `.docx` হিসেবে সেভ করুন। |
| "That file took too long to read" | ছোট ছোট ভাগে ভাগ করুন। |

<!-- section: commands -->
## ৮. নির্দেশ

| যা দেখছেন | যা করবেন |
|---|---|
| "I do not know that name yet" | **Link** চেপে প্রোগ্রাম, ফোল্ডার বা ওয়েবসাইট বাছুন। |
| "I may only search folders that you have approved" | **Choose a folder** চাপুন। |
| "I started it, but I have not seen its window yet" | Taskbar দেখুন। কিছু প্রোগ্রাম খুলতে সময় নেয়। |
| Pilot বন্ধ করে রাখা | এই build-এ Pilot-এর নিরাপত্তা পরীক্ষার প্রমাণ নেই। আনুষ্ঠানিক প্যাকেজ ব্যবহার করুন। |

<!-- section: recover -->
## ৯. হঠাৎ বন্ধ হওয়া বা ড্রাইভ খুলে যাওয়ার পর

১. ULTRON চালু করে vault খুলুন। হঠাৎ বন্ধ হলে এটি নিজের ডেটাবেস যাচাই করে।

২. ডেটাবেস নষ্ট বললে **Settings**, **Backup** খুলে সর্বশেষ backup ফিরিয়ে আনুন।

৩. Windows ড্রাইভ মেরামত করতে চাইলে আগে `ULTRON` ফোল্ডারটি PC-তে কপি করুন।

> **সতর্কতা:** `recovery` ফোল্ডার মুছবেন না। এতে আপনার backup এবং restore-এর সময় সরিয়ে রাখা তথ্য থাকে।

<!-- section: help -->
## ১০. সাহায্য চাওয়া

**Settings**, **About** খুলে **Show** ও **Copy** চাপুন। এই তথ্যে কোনো কথোপকথন, ডকুমেন্ট, key বা ব্যক্তিগত ফোল্ডারের নাম থাকে না।

> **সতর্কতা:** Vault-এর পাসওয়ার্ড, recovery key, cloud key, কিংবা `vault` ও `data` ফোল্ডার কাউকে পাঠাবেন না।
