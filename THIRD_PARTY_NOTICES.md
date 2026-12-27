# Third-party notices

ULTRON ships with, or is built from, the parts below. The program parts are unchanged. The fonts were
converted from WOFF2 to TTF and their family names were set, which the OFL allows. The full licence texts are in `docs/licenses` of the Windows
package and in `packaging/licences` of the source code. This file is written by `tools/licences.py`.

| Part | Version | Licence | Used for |
|---|---|---|---|
| [Python](https://github.com/astral-sh/python-build-standalone) | 3.14.6 (python-build-standalone) | PSF-2.0 | Runs ULTRON |
| [annotated-types](https://pypi.org/project/annotated-types/0.8.0/) | 0.8.0 | MIT | Needed by Pydantic |
| [anyio](https://pypi.org/project/anyio/4.16.0/) | 4.16.0 | MIT | Needed by HTTPX |
| [certifi](https://pypi.org/project/certifi/2026.11.20/) | 2026.11.20 | MPL-2.0 | Trusted certificates for provider connections |
| [cffi](https://pypi.org/project/cffi/2.1.1/) | 2.1.1 | MIT-0 | Needed by sounddevice |
| [cryptography](https://pypi.org/project/cryptography/51.0.1/) | 51.0.1 | Apache-2.0 OR BSD-3-Clause | Vault and backup encryption (AES-GCM, Argon2id, HKDF) |
| [h11](https://pypi.org/project/h11/0.16.0/) | 0.16.0 | MIT | HTTP protocol, needed by HTTPX |
| [httpcore](https://pypi.org/project/httpcore/1.0.9/) | 1.0.9 | BSD-3-Clause | Needed by HTTPX |
| [httpx](https://pypi.org/project/httpx/0.29.0/) | 0.29.0 | BSD-3-Clause | Connections to the local engine and to cloud providers |
| [idna](https://pypi.org/project/idna/3.22/) | 3.22 | BSD-3-Clause | Internet names, needed by HTTPX |
| [lxml](https://pypi.org/project/lxml/6.2.1/) | 6.2.1 | BSD-3-Clause | Needed by python-docx |
| [pillow](https://pypi.org/project/pillow/13.0.0/) | 13.0.0 | MIT-CMU | Reads and cleans pictures |
| [psutil](https://pypi.org/project/psutil/7.2.2/) | 7.2.2 | BSD-3-Clause | CPU and memory readings |
| [pydantic](https://pypi.org/project/pydantic/2.14.4/) | 2.14.4 | MIT | Checks settings and actions |
| [pydantic_core](https://pypi.org/project/pydantic_core/2.50.5/) | 2.50.5 | MIT | Needed by Pydantic |
| [pyopen-wakeword](https://pypi.org/project/pyopen-wakeword/1.1.0/) | 1.1.0 | Apache-2.0 | Finds “Hey, ULTRON”: the TensorFlow Lite library and two feature networks. Its phrase models are not shipped |
| [pypdfium2](https://pypi.org/project/pypdfium2/5.16.1/) | 5.16.1 | BSD-3-Clause, Apache-2.0, dependency licenses | Reads PDF text, with PDFium inside |
| [PySide6_Essentials](https://pypi.org/project/PySide6_Essentials/6.12.1/) | 6.12.1 | LGPL-3.0-only | The interface (Qt for Python), used unchanged as separate libraries |
| [python-docx](https://pypi.org/project/python-docx/1.2.0/) | 1.2.0 | MIT | Reads Word documents |
| [shiboken6](https://pypi.org/project/shiboken6/6.12.1/) | 6.12.1 | LGPL-3.0-only | Needed by Qt for Python |
| [sounddevice](https://pypi.org/project/sounddevice/0.5.6/) | 0.5.6 | MIT | Microphone and speaker access, with PortAudio inside |
| [sqlcipher3](https://pypi.org/project/sqlcipher3/0.7.0/) | 0.7.0 | Zlib | Encrypted database, with SQLCipher and OpenSSL inside |
| [typing_extensions](https://pypi.org/project/typing_extensions/4.16.0/) | 4.16.0 | PSF-2.0 | Needed by Pydantic |
| [typing-inspection](https://pypi.org/project/typing-inspection/0.4.5/) | 0.4.5 | MIT | Needed by Pydantic |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | 1.2.0, tag b13723 | MIT | Runs local AI models |
| [cpp-httplib](https://github.com/yhirose/cpp-httplib) | in llama.cpp | MIT | Local web server inside llama.cpp |
| [JSON for Modern C++](https://github.com/nlohmann/json) | in llama.cpp | MIT | JSON inside llama.cpp |
| [miniaudio](https://github.com/mackron/miniaudio) | in llama.cpp | MIT-0 | Sound file reading inside llama.cpp |
| [Wuffs](https://github.com/google/wuffs) | in llama.cpp | Apache-2.0 OR MIT | Picture reading inside llama.cpp |
| [xxHash, SHA-1 and SHA-256 helpers](https://github.com/ggml-org/llama.cpp/tree/master/vendor/hash) | in llama.cpp | BSD-2-Clause, public domain | File checks inside llama.cpp |
| [SQLCipher](https://github.com/sqlcipher/sqlcipher) | 4.22 | BSD-3-Clause | Database encryption, inside sqlcipher3 |
| [PortAudio](https://github.com/PortAudio/portaudio) | 19.7 | MIT | Sound access, inside sounddevice |
| [PDFium](https://pdfium.googlesource.com/pdfium) | in pypdfium2 | Apache-2.0 and BSD-3-Clause | PDF reader, inside pypdfium2 |
| [OpenSSL](https://www.openssl.org) | in cryptography and sqlcipher3 | Apache-2.0 | Encryption building blocks |
| [TensorFlow Lite](https://github.com/tensorflow/tensorflow) | in pyopen-wakeword | Apache-2.0 | Runs the small networks that find the phrase |
| [Google speech embedding model](https://github.com/dscripka/openWakeWord) | in pyopen-wakeword | Apache-2.0 | Describes speech for the phrase network; converted by openWakeWord |
| [Inter](https://github.com/rsms/inter) | 6.0 | OFL-1.1 | Interface font |
| [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono) | 6.0 | OFL-1.1 | Interface font |
| [Barlow and Barlow Condensed](https://github.com/jpt/barlow) | 6.0 | OFL-1.1 | Interface fonts |
| [Noto Sans Bengali](https://github.com/notofonts/bengali) | 6.0 | OFL-1.1 | Bangla text |
| [SmolLM2-135M-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct) | Q4_1 GGUF | Apache-2.0 | Small starter model, separate download |

Microsoft Visual C++ runtime libraries come with the Python runtime and Qt for Python, under Microsoft's redistribution terms.

## Models that are not included

Models you download inside ULTRON come straight from their publisher under their own licence, which is shown before the download.
