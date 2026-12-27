# Installation guide

Choose one way:

| | For whom | Time |
|---|---|---|
| [Ready-made Windows app](#ready-made-windows-app) | Everyone. No programming, no installation | A few minutes |
| [From source on Windows](#from-source-on-windows) | People who want to read or change the code | About 15 minutes |
| [Linux](#linux) | Development on Linux | About 15 minutes |

## Ready-made Windows app

You need 64-bit Windows 10 (version 1809 or newer) or Windows 11, 8 GB of memory, and a processor with AVX2, which most PCs since 2015 have.

1. Open the **Releases** page of the repository. If there is no release yet, use the source code instead.
2. Download these files:
   - `ULTRON-1.1.0rc1-windows-x64.zip`, the app
   - `ULTRON-1.1.0rc1-starter-model.zip`, a small AI model for a first try without internet (optional)
   - `SHA256SUMS.txt`, the fingerprints of both
3. [Check the download](#check-the-download).
4. Right-click the app ZIP, choose **Extract All**, and choose a place, for example `D:\`. You get the folder `D:\ULTRON`.
5. Extract the starter model into the same place. Its `ULTRON` folder joins the first one.
6. Open `ULTRON.exe`.

Do not start ULTRON from inside the ZIP, and do not start it as administrator.

To remove ULTRON, delete its folder. Nothing else was installed.

### Check the download

1. Open the folder with the ZIP files. Right-click in it and choose **Open in Terminal**.
2. Type:

   ```powershell
   Get-FileHash .\ULTRON-1.1.0rc1-windows-x64.zip
   ```

3. Compare the long number with the one in `SHA256SUMS.txt`. Capital and small letters do not matter. If the numbers differ, delete the ZIP.

If Windows then shows “Windows protected your PC”, choose **More info** and **Run anyway**. It appears because the app is not signed.

## From source on Windows

### 1. Install Python 3.14

Download it from [python.org](https://www.python.org/downloads/) and install it with the normal choices. Then open a **new** terminal and check:

```powershell
py -3.14 --version
```

It must answer `Python 3.14` and a number.

### 2. Get the source code

On the repository page, press **Code**, then **Download ZIP**, and extract it. If you use Git, `git clone` with the address shown there does the same.

### 3. Open a terminal in the project folder

Open the folder that contains `pyproject.toml`. Right-click in it and choose **Open in Terminal**. On Windows 10, hold Shift, right-click, and choose **Open PowerShell window here**.

### 4. Install the packages

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -e .
```

The first line makes a private Python folder named `.venv`, so nothing else on your PC changes. The second downloads all packages into it.

### 5. Start ULTRON

```powershell
$env:ULTRON_HOME = "$HOME\ultron-data"
.venv\Scripts\python -m ultron
```

The first line says where ULTRON keeps your data, and is needed again in every new terminal. Choose a folder outside the project folder.

If you use the old Command Prompt instead of PowerShell, write the first line as `set ULTRON_HOME=%USERPROFILE%\ultron-data`.

### 6. Local AI with the source code

The engine that runs local models is a separate program. Without it, ULTRON still works with a cloud provider.

1. Start ULTRON once, so that it creates its data folder. Close it again.
2. Download the ready-made app from the **Releases** page and extract it.
3. Copy its `engine` folder into your data folder. You then have `ultron-data\engine\llama-server.exe`.
4. For a first try, also copy the file from the starter model ZIP into `ultron-data\models`.
5. Start ULTRON again. For good answers, download the recommended model in **Settings**, **AI models**.

If there is no release, take llama.cpp from [its own releases](https://github.com/ggml-org/llama.cpp/releases/tag/b13723): download `llama-b13723-bin-win-cpu-x64.zip` and extract all its files into `ultron-data\engine`. ULTRON was tested with version b13723. This Windows download did not pass our test under Wine: on a processor with AMX it stopped, and without that part it was very slow. It has not been tried on a real PC.

## Linux

Linux is meant for development. Opening apps, Pilot and the ready-made app are for Windows only. These steps were tested on a clean Ubuntu 24.04.

1. Install the system libraries:

   ```bash
   sudo apt-get update
   sudo apt-get install -y libegl1 libgl1 libglib2.0-0t64 libfontconfig1 libdbus-1-3 libxkbcommon-x11-0 \
     libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libxcb-xkb1 libportaudio2 libgomp1
   ```

2. Install Python 3.14. Ubuntu 24.04 does not have it. One way is [uv](https://docs.astral.sh/uv/getting-started/installation/):

   ```bash
   uv python install 3.14
   uv venv --seed --python 3.14 .venv
   ```

   If `python3.14` is already on your system, use `python3.14 -m venv .venv` instead.

3. In the project folder, install the packages and start:

   ```bash
   .venv/bin/python -m pip install -e .
   export ULTRON_HOME="$HOME/ultron-data"
   .venv/bin/python -m ultron
   ```

4. For local AI, download `llama-b13723-bin-ubuntu-x64.tar.gz` from the [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases/tag/b13723), and put everything from its inner folder into `$ULTRON_HOME/engine`.

## Check the installation

Let ULTRON test itself. Use a new data folder, because the test creates its own vault.

Windows:

```powershell
$env:ULTRON_HOME = "$HOME\ultron-test"
.venv\Scripts\python -m ultron --self-test report.json
```

Linux:

```bash
ULTRON_HOME="$HOME/ultron-test" .venv/bin/python -m ultron --self-test report.json
```

`report.json` then shows `passed` and `total`. Without the engine and a model in the test folder, the check “local AI answers offline” fails. With them, all checks passed in our tests: 33 of 33 with the Windows files, 29 of 29 on Linux, where some checks do not apply.

## Tools for developers

To run the tests and checks as well, install the project with its developer tools:

```powershell
.venv\Scripts\python -m pip install -e ".[dev]"
```

The commands are in the [developer guide](docs/developer/DEVELOPER_GUIDE.md#checks).

## Update

**Ready-made app:** follow [the manual](docs/user-manual/english/manual.md#17-move-update-or-remove-ultron). Your data stays.

**Source code:** get the new source code, then run the `pip install` line again. Your data is in `ULTRON_HOME` and is not touched.

## If something goes wrong

See [Troubleshooting](README.md#troubleshooting) in the README, and the [troubleshooting guide](docs/user-manual/english/troubleshooting.md).
