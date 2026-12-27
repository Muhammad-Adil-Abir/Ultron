# Developer guide

## Set up

The complete steps for Windows and Linux are in [INSTALLATION.md](../../INSTALLATION.md). In short:

1. Install Python 3.14.
2. `python -m pip install -e ".[dev]"`
3. Set `ULTRON_HOME` to a folder outside the project. ULTRON creates it and keeps all its data there.
4. `python -m ultron`

For local AI, put `llama-server` (or `llama-server.exe`) in `ULTRON_HOME/engine` and a `.gguf` file in `ULTRON_HOME/models`, then approve the model in Settings.

Everything except desktop control works on Linux as well, which is handy for development.

## Checks

| Command | Checks |
|---|---|
| `ruff check .` | Style, common mistakes, security patterns |
| `ruff format --check src tools` | Format |
| `mypy` | Types |
| `pytest` | All tests that can run on this PC |
| `python tools/check_repository.py` | Keys, private paths, large files, broken links |

Optional variables switch more tests on:

| Variable | Meaning |
|---|---|
| `ULTRON_TEST_ENGINE`, `ULTRON_TEST_MODEL` | Real llama.cpp and a real model |
| `ULTRON_TEST_AUDIO=1` | A virtual sound card with the sinks `speech` and `out` (PulseAudio), and espeak-ng |
| `ULTRON_TEST_LOOPBACK=1` | Voice Mode through the sound system; the default loudspeaker must feed the default microphone |
| `ULTRON_TEST_PACKAGE` | The built Windows folder, tested through `ULTRON.exe` |
| `ULTRON_EVIDENCE` | File that receives every result with its catalogue number |

Tests are marked with their catalogue number, for example `@pytest.mark.tid("T-38")`. The numbers are explained in `docs/testing/catalogue.json`, and the link to each requirement is in `docs/requirements/requirements.json`.

`tests/mock_provider.py` is a simulated cloud provider. It speaks the documented formats and can be told to fail in every way that matters. Point a provider at it with `cloud.test_base_urls`, which accepts only addresses on the same PC.

## Build the Windows folder

The package can be built on Windows or Linux. Only step 1 needs Linux. The build changes nothing outside its own folders.

It needs the developer tools of this project, [uv](https://docs.astral.sh/uv/getting-started/installation/) and Zig (`python -m pip install ziglang==0.17.1`). Step 1 also needs CMake, Ninja and Git.

1. Engine: check out llama.cpp at commit `a08d6ab` (tag b13723), then `tools/engine/build_engine.sh LLAMA_FOLDER BUILD_FOLDER "python3 -m ziglang"`.
2. Runtime: `uv python install cpython-3.14.6-windows-x86_64-none --install-dir runtime --no-bin`.
3. Packages: `uv pip install --python-platform x86_64-pc-windows-msvc --python-version 3.14 --only-binary :all: --no-deps --require-hashes -r packaging/requirements-windows.txt --target packages`. `--no-deps` leaves out numpy, which ULTRON does not use.
4. Manuals: `python tools/build_manuals.py`. With `--chrome=PATH_TO_CHROME` it makes the PDFs again too.
5. Package:

```
python tools/build_windows.py --python runtime/cpython-3.14.6-windows-x86_64-none --packages packages \
  --engine BUILD_FOLDER/out/bin/llama-server.exe --engine-version "1.2.0 (tag b13723)" \
  --model SmolLM2-135M-Instruct.Q4_1.gguf --evidence docs/testing/results/windows.json --out dist
```

The build stops if a library is missing, if a file is not 64-bit, if a script or installer slipped in, or if a private path or key is found.

**Pilot** is available only when the evidence file shows every T-38 and T-39 test as passed with Windows files. There is no other switch.

## Tools

| File | Job |
|---|---|
| `tools/build_windows.py` | Portable folder, ZIPs, fingerprints |
| `tools/build_manuals.py` | Web pages and PDFs from both manuals |
| `tools/make_screenshots.py` | Pictures for the manuals, from the real program |
| `tools/make_icon.py`, `tools/make_core.py` | The icon, and the particle core of the default theme |
| `tools/wake` | Training and evaluation of the wake phrase |
| `tools/licences.py` | Notices, licence texts and SBOM |
| `tools/report_tests.py` | Test report and requirement coverage from the evidence files |
| `tools/check_repository.py` | Looks for keys, private paths, large files and missing documents |
| `tools/soak.py` | Endurance run |

## Add or change a theme

A built-in theme is a JSON file in `src/ultron/assets/themes` and a key in `BUILT_IN` in `interface/theme.py`. Its fields are described in the `Theme` class. New drawings of the core go into `interface/reactor.py`. Ask `theme.current` for every colour, and call `retint` after a change.

## Change the wake phrase

Follow `tools/wake/README.md` with another phrase, then write the new network to `src/ultron/assets/wake/hey-ultron.bin`. Run the evaluation again and update `docs/testing/WAKE_WORD_EVALUATION.md`.

## Add an action

1. Add a frozen class in `desktop_control/actions.py`, with a fixed `kind` and limits on every field.
2. Add its target check in `targets.py`, and its plan in `pipeline.py`: level, what the user sees, how it runs, and how the result is checked.
3. Add the phrases to `commands.py`.
4. Extend `test_permission_table` and `test_failure_is_never_reported_as_success`. Decide whether Pilot may use it.

## Add a provider

Add a `Provider` to `cloud_ai/providers.py` with its address, models, prices, data note and the date you checked them. If it speaks the OpenAI or Anthropic format, nothing else is needed. The gate allows only addresses from this table.
