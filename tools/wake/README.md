# Tools for the wake phrase

These scripts trained and tested the network in `src/ultron/assets/wake/hey-ultron.bin`. Users never need them. They want Python 3.12, about 15 GB of space and three hours on two processor cores.

Set `WAKE_WORK` to an empty folder and put these into it:

| Folder | Content |
|---|---|
| `kok` | Kokoro-82M: `kokoro-q8.onnx` and the voices of the npm package `kokoro-js` in `package/voices` |
| `openwakeword/resources/models` | `melspectrogram.onnx` and `embedding_model.onnx` from the openwakeword 0.4.0 package |
| `snsd` | github.com/microsoft/MS-SNSD |
| `pv` | github.com/Picovoice/wake-word-benchmark |
| `esc` | github.com/karolpiczak/ESC-50, for testing only |

Then, from the root of the project:

1. `python -m tools.wake.make_speech` and `python -m tools.wake.robots`: computer-made calls and other phrases
2. `python -m tools.wake.prepare NAME` for `pos_a`, `pos_b`, `pos_a_more`, `pos_b_more`, `neg_a`, `neg_b`, `cut_a`, `cut_b`, `noise`, `real`, `real2`
3. `python -m tools.wake.train m3 pos_a,pos_b,pos_a_more,pos_b_more neg_a,neg_b,cut_a,cut_b,noise,real,real2 14000`
4. `python -m tools.wake.recordings phrases`: the long test recordings
5. `python -m tools.wake.run_engine FOLDER=m3.bin NAMES`: ULTRON's own engine over them, with Python 3.14
6. `python -m tools.wake.count FOLDER 0.3,0.5,0.75`: hits and false alarms

`prepare real2` reads a file `fe/first9000.txt` with the names of the speech files that are kept away from it.
