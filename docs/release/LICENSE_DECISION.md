# Open decision: the licence

ULTRON's own code has no licence yet, so all rights are reserved. Only the owner can decide this.

**Recommendation: Apache-2.0.** It is widely understood, allows free use, and includes a clear patent rule and trademark protection. It also fits with every part that ships in the package.

| Option | Good for | Consider |
|---|---|---|
| Apache-2.0 | Wide use, clear patent rule | Others may build closed products from it |
| MIT | Shortest text | No patent rule |
| GPL-3.0 | Changes must stay open when shared | Some companies avoid it |
| No licence | You keep every right | Nobody else may legally use or change the code |

This is not legal advice.

After the decision: replace `LICENSE` with the licence text, add the name to `pyproject.toml`, and change the section "Licence" in `README.md` and the note in `CONTRIBUTING.md`.

## Duties that apply in any case

- **Qt for Python (LGPL-3.0):** the libraries must stay separate and replaceable, and the licence texts must be included. Both are done.
- **Fonts (OFL-1.1):** they may not be sold on their own. The licence texts are included.
- **Phrase finder:** the package holds one library (TensorFlow Lite, Apache-2.0) and two feature networks from pyopen-wakeword (Apache-2.0). openWakeWord, where the networks come from, says that the speech model is Google's and under Apache-2.0. The same page also says that its ready-made models are for non-commercial use. This project reads that as the finished phrase models, which ULTRON does not ship. The author should be asked before a commercial release.
- **ULTRON's own phrase network:** trained in this project with computer voices and open recordings, listed in [the evaluation](../testing/WAKE_WORD_EVALUATION.md). It falls under the licence you choose for ULTRON.
- **Models:** the recommended model is downloaded from its publisher and is not part of the package. The starter model is Apache-2.0.

## The look

The reference picture supplied by the owner shows the window of another project, OpenUltron (github.com/codeWithNitish01/OpenUltron, Apache-2.0). ULTRON follows its arrangement, colours and mood, as asked. Every line of code, icon, ring and the particle core were made new for this project; no file, picture, name or credit line was copied. Before a public release, either ask that project for its agreement, or change the look further. A theme file can change the colours and fonts at any time.

## The name

"Ultron" is the name of a well-known comic and film character, and it is used by other products. The name should be checked, or changed, before a public release. The project uses no artwork, logo or text from that character.
