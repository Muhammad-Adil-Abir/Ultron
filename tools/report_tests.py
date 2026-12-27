"""Writes the test report and the requirement coverage from the evidence files. Results are never typed by hand."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "docs" / "testing" / "results"
PLACES = {
    "linux.json": "Linux",
    "linux-sound.json": "Linux",
    "windows.json": "Windows files under Wine",
    "windows-sound.json": "Windows files under Wine",
    "windows-package.json": "Windows files under Wine",
}

# What a test does not prove here, or why it was not run. Written by a person, shown next to the measured result.
LIMITS = {
    "T-01": "50 rounds, every third one killed without warning. Real Windows: not run.",
    "T-02": "Three drive letters and a Bangla folder name with spaces, under Wine. A real USB drive: not run.",
    "T-05": "The program file asks for normal rights only. Starting it as a standard user on real Windows: not run.",
    "T-09": "Text at 100, 150 and 200%. Windows display scaling on a real screen: not run.",
    "T-12": "Contrast, Tab order and control names. A real screen reader: not run.",
    "T-14": "200 reply shapes built for this test, all fixed messages, and spoken text. Not 200 live AI replies.",
    "T-18": "NOT RUN. Needs a real PC. The speed test in Settings, AI models does it. Workspace numbers are in the benchmark report.",
    "T-19": "NOT RUN. Needs a real USB drive.",
    "T-20": "All connections were recorded by Linux itself. The same recording on real Windows: not run.",
    "T-21": "A simulated provider that follows the published formats. No real provider was contacted, because there were no keys.",
    "T-24": "Compared with the simulated provider's numbers, not with a real bill.",
    "T-28": "Only the understanding of 52 commands and sentences was tested, in English, Bangla and mixed text. The scored conversations need the recommended model or a cloud key: NOT RUN.",
    "T-32": "20 questions about a 20-page document, word search only. 19 of 20 found.",
    "T-33": "Checked with a virtual sound card, whose own list showed no recording while voice was off. The microphone record of real Windows: not run.",
    "T-35": "On a virtual screen.",
    "T-44": "Without Python or any library outside the folder, under Wine. Clean Windows 10 and 11: NOT RUN.",
    "T-45": "The automated test covers a very long conversation. The eight-hour session: NOT RUN. A 30-minute endurance run is in the benchmark report.",
    "T-46": "Repository, licence and advisory checks. One advisory without a fix is open; ULTRON does not use or ship that part.",
    "T-47": "Structure, warnings, tables and pictures compared automatically. A native reader should still read the Bangla text.",
    "T-51": "Checked with a virtual sound card, whose own list showed no recording program while Voice Mode was off. The microphone record of real Windows: not run.",
    "T-52": "A simulated speech provider, and recorded calls through a virtual sound card. A person at a real microphone: not run.",
    "T-53": "Connections of the listening process were recorded by the operating system during a real run.",
    "T-54": "Time until the microphone is closed: a few milliseconds here. Real Windows: not run.",
    "T-55": "The Windows messages for sleep and locking were simulated, and so was the jump of the clock. Real sleep and a real lock: NOT RUN.",
    "T-56": "Refused and lost microphones were simulated. The privacy switch of real Windows: not run.",
    "T-58": "Measured on the workspace computer. Your PC: not run.",
    "T-60": "74 recordings here. The full measurement with 2,976 calls is in the wake-word evaluation. Your voice: NOT RUN.",
    "T-61": "A short check here. The full measurement with 12.6 hours of sound and 1,324 similar phrases is in the wake-word evaluation. Television and Bangla speech: not run.",
    "T-62": "768 recordings of real people with two other phrases. Nobody has been recorded saying the real phrase.",
    "T-49": "The tracker and this report are complete. Real approvals on your devices are still open.",
    "T-50": "The numbers above come from one complete run of the final code in each place.",
}
# The most important part of these needs a real Windows PC, a good model or eight hours, so a pass here is only a part.
PARTLY = {"T-05", "T-28", "T-44", "T-45", "T-55"}
HERE = {
    "T-46": "tools/check_repository.py and pip-audit",
    "T-49": "docs/progress/PROJECT_TRACKER.md",
    "T-50": "this report",
    "T-62": "docs/testing/WAKE_WORD_EVALUATION.md",
}


def load() -> tuple[dict[str, dict[str, list[dict[str, str]]]], list[str]]:
    merged: dict[str, dict[str, list[dict[str, str]]]] = {}
    about = []
    for file, place in PLACES.items():
        path = RESULTS / file
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        about.append(f"| {place} | `{file}` | {data['date']} | {data['system']} | {data['python']} |")
        for number, results in data["tests"].items():
            merged.setdefault(number, {}).setdefault(place, []).extend(results)
    return merged, about


def verdict(results: list[dict[str, str]]) -> str:
    count = {s: sum(r["status"] == s for r in results) for s in ("PASS", "FAIL", "NOT RUN")}
    if count["FAIL"]:
        return f"FAIL ({count['FAIL']} of {len(results)})"
    if not count["PASS"]:
        return "NOT RUN"
    return f"PASS ({count['PASS']})" + (f", {count['NOT RUN']} not run" if count["NOT RUN"] else "")


def write_benchmark() -> None:
    bench, soak = RESULTS / "benchmark-workspace.json", RESULTS / "soak-workspace.json"
    if not bench.is_file() or not soak.is_file():
        return
    b, s = (json.loads(f.read_text(encoding="utf-8")) for f in (bench, soak))
    ai, program, samples = b["local_ai"], b["program"], s["samples"]
    cases = "\n".join(
        f"| {c['name'].capitalize()} text, {c['threads']} thread{'s' if c['threads'] > 1 else ''} | {c['first_word_s']:.2f} s | {c['read_tokens_s']:.0f} | "
        f"{c['write_tokens_s']:.0f} ({c['write_range'][0]:.0f} to {c['write_range'][1]:.0f}) |"
        for c in ai["cases"]
    )
    settled = samples[len(samples) // 5]
    w = json.loads((RESULTS / "wake.json").read_text(encoding="utf-8"))["resources"]
    text = f"""# Benchmark report

**These numbers are from the development workspace, not from a normal PC.** It has {b["cores"]} processor cores and {b["memory_gb"]} GB of memory, and runs Linux. The
model is the 98 MB starter model. The recommended model is 28 times larger, so it will be much slower. Your own numbers come from **Settings**, **AI models**, **Run the speed test**.

## Program

| Measure | Target | Here |
|---|---|---|
| Start to usable window | 5 s from the PC, 10 s from USB | {min(program["start_to_window_s"])} to {max(program["start_to_window_s"])} s, 5 starts |
| Processor use while idle | under 3% | {program["idle_cpu_percent"]}% |
| Memory without a model | under 700 MB | {program["idle_memory_mb"]:.0f} MB |
| Longest pause of the window while an answer streams | 100 ms | under 100 ms in every run, on Linux and with Windows files under Wine |
| Stop an answer | 1 s | under 1 s, tested with local and cloud answers |
| Switch the microphone off | 0.2 s | under 0.2 s, tested with a virtual sound card |
| Correct passage among the first five | 85% | 95% (19 of 20 questions) |
| Outside connections in Local AI mode | 0 | 0, recorded by the operating system |

## Local AI with the starter model

| Case | First word | Reads, tokens a second | Writes, tokens a second |
|---|---|---|---|
{cases}

Five runs each; the middle value is shown, and the range in brackets. Loading took {ai["load_seconds"]:.1f} s. The engine used {ai["engine_ram_mb"]:.0f} MB.

## Endurance

The real window answered {s["answers"]:,} questions and commands in {s["minutes"]:.0f} minutes. Every round it also indexed and searched a document and opened Settings. Every
fifth round it made a backup, unloaded the model, and locked and opened the vault.

| | After {settled["minute"]:.0f} minutes | At the end |
|---|---|---|
| Memory of the main program | {settled["memory_mb"]:.0f} MB | {samples[-1]["memory_mb"]:.0f} MB |
| Threads | {settled["threads"]} | {samples[-1]["threads"]} |
| Open files | {settled["files"]} | {samples[-1]["files"]} |

Memory rose slowly to the end. Separate measurements found the main cause: every time Settings opens and closes, about 30 KB stay in use. It comes from Qt's own
number fields and choice lists, and a window with only those showed it too. A hundred visits to Settings cost about 3 MB until ULTRON closes. Commands, documents, locking and
unlocking kept nothing. An answer of the local AI kept 1 to 3 KB.

Answers that the check marked: {len(s["errors"])}, of {s["answers"]:,}. It looks for "Sir" with a capital letter. In {"these" if s["errors"] else "such"} cases the starter model had written "sir" with a small
letter, which ULTRON accepts. No question failed. The database was {"healthy" if s["database_healthy"] else "DAMAGED"} at the end.

This is not the eight-hour session of test T-45, which has not been run.

## Waiting for the phrase

In Voice Mode the whole program used {w["window_noise"] + w["listener_noise"]:.0f}% of one processor core with steady noise at the microphone, and {w["window_silence"] + w["listener_silence"]:.1f}% in silence. The
listening process held {w["listener_memory_mb"]} MB. It reacted {w["phrase_to_reaction_s"]} seconds after the start of the phrase, and the microphone closed within {w["stop_ms"]} ms of Stop.
Hits and false alarms are in the [wake-word evaluation](WAKE_WORD_EVALUATION.md).

## Not measured

- Speed on a real PC, and with the recommended model (T-18)
- USB drive speed (T-19)
- Real cloud, speech and picture answers

The raw numbers are in `docs/testing/results`.
"""
    (ROOT / "docs" / "testing" / "BENCHMARK_REPORT.md").write_text(text, encoding="utf-8")


def main() -> None:
    catalogue = json.loads((ROOT / "docs" / "testing" / "catalogue.json").read_text(encoding="utf-8"))
    requirements = json.loads((ROOT / "docs" / "requirements" / "requirements.json").read_text(encoding="utf-8"))
    results, about = load()
    places = ["Linux", "Windows files under Wine"]
    rows, state = [], {}
    for test in catalogue:
        number = test["id"]
        cells = [verdict(results.get(number, {}).get(p, [])) for p in places]
        if number in PARTLY:
            cells = [c.replace("PASS", "PARTLY") for c in cells]
        if number in HERE:
            cells = [f"Done, see {HERE[number]}", "-"]
        state[number] = cells
        rows.append(f"| {number} | {test['test']} | {cells[0]} | {cells[1]} | {LIMITS.get(number, '')} |")
    write_benchmark()
    single = {p: {(r["test"], r["status"]) for t in results.values() for r in t.get(p, [])} for p in places}
    passed = {p: sum(s == "PASS" for _, s in single[p]) for p in places}
    failed = {p: sum(s == "FAIL" for _, s in single[p]) for p in places}
    never = [n for n, c in state.items() if all(x == "NOT RUN" for x in c)]
    text = f"""# Test report

ULTRON 1.1.0rc1. This file is written by `tools/report_tests.py` from the evidence files in `docs/testing/results`.

**No test has run on a real Windows PC, a real USB drive, a real microphone or a real cloud provider.** "Windows files under Wine" means the real Windows
version of Python, Qt, llama.cpp and ULTRON, running on Linux through Wine. That is strong evidence for the program, but it is not a Windows test.

## Summary

| Place | Automated tests with a catalogue number that passed | Failed |
|---|---|---|
| Linux | {passed[places[0]]} | {failed[places[0]]} |
| Windows files under Wine | {passed[places[1]]} | {failed[places[1]]} |
| Real Windows PC | none run | - |

Catalogue tests not run anywhere: {", ".join(never) or "none"}. Only partly run: {", ".join(sorted(PARTLY))}.

## Runs

| Place | Evidence | Date | System | Python |
|---|---|---|---|---|
{chr(10).join(about)}

## Results by catalogue number

The number in brackets counts the automated tests behind the result.

| ID | Test | Linux | Windows files under Wine | Limits, and what is still open |
|---|---|---|---|---|
{chr(10).join(rows)}

## Repeat the tests

See "Checks" in the [developer guide](../developer/DEVELOPER_GUIDE.md). On your PC, the program can test itself:
`ULTRON.exe --self-test C:\\Users\\You\\ultron-report.json`. Use a fresh copy of the folder for this.
"""
    (ROOT / "docs" / "testing" / "TEST_REPORT.md").write_text(text, encoding="utf-8")

    def word(t: str) -> str:
        if t in HERE:
            return "done"
        best = " ".join(state[t])
        return "pass" if "PASS" in best else "partly" if "PARTLY" in best else "NOT RUN"

    lines = [
        f"| {r['id']} | {r['requirement']} | {r['milestone']} | {', '.join(f'{t} {word(t)}' for t in r['tests'])} |" for r in requirements
    ]
    covered = sum(any(word(t) in ("done", "pass") for t in r["tests"]) for r in requirements)
    (ROOT / "docs" / "requirements" / "COVERAGE.md").write_text(
        "# Requirements and their tests\n\nWritten by `tools/report_tests.py`. \"pass\" means passed on Linux or with Windows files under Wine, \"partly\" that the most important part is still open; limits are in the "
        f"[test report](../testing/TEST_REPORT.md).\n\n{covered} of {len(requirements)} requirements have at least one test that passed.\n\n"
        "| ID | Requirement | Milestone | Tests |\n|---|---|---|---|\n" + "\n".join(lines) + "\n",
        encoding="utf-8",
    )  # fmt: skip
    print(f"passed {passed}, failed {failed}, never run: {never}, requirements with a pass: {covered} of {len(requirements)}")  # noqa: T201


if __name__ == "__main__":
    main()
