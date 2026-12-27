# Wake-word evaluation

"Hey, ULTRON" is found by a small network that was trained for this project and runs on the light engine of pyopen-wakeword. It was the only candidate that met the targets. Measured on 27 December 2026 in the cloud workspace, with recordings. **Real voices saying the phrase, real microphones and real rooms have not been tested.**

## Targets, set before the measurements

| Target at normal sensitivity | Result | |
|---|---|---|
| At least 95% of calls found in quiet | 98.4% (374 of 380) | met |
| At least 90% found with noise 10 dB below the voice | 92.4% (351 of 380) | met |
| At most 1 false alarm in 2 hours of continuous speech | 2 in 8.9 hours | met |
| Under 3% of one processor core in a quiet room, under 10% with sound | 0.4% and 5 to 7% | met |
| Under 150 MB of memory | 52 MB on Linux, 49 MB with the Windows files | met |
| The same method finds other phrases spoken by real people, at least 80% | 97.0% and 99.7% | met |

## Candidates

| Engine | Windows, Python 3.14 | Licence | Privacy | Outcome |
|---|---|---|---|---|
| Own network on pyopen-wakeword 1.1.0 (TensorFlow Lite) | Yes, run with the Windows files | Apache-2.0; two feature networks, see [the licence notes](../release/LICENSE_DECISION.md) | Works offline, no account | **Chosen** |
| PocketSphinx 5.1.1 | No ready package for Python 3.14 | BSD, model included | Works offline | Tested. Missed one call in four, and took one in ten similar phrases for the call |
| sherpa-onnx 2.0.4, GigaSpeech keyword model | Yes | Apache-2.0 | Works offline | Tested. Missed more than half of the calls: it does not know the word "ULTRON" |
| sherpa-onnx 2.0.4, Chinese and English phoneme model | Yes | Not stated in the download | Works offline | Tried with 100 calls, found 9. Dropped |
| openWakeWord, ready-made models | Yes | Non-commercial for the models | Works offline | No model for this phrase, and the licence does not fit |
| Porcupine | Yes | Proprietary, needs an access key | Checks the key online at the start | Not tested: an offline program cannot depend on that |
| Vosk 0.3.45 | Library yes | Apache-2.0 | Works offline | Not tested: its speech models could not be downloaded in the workspace |

PocketSphinx and sherpa-onnx were tried with a few settings, and the table below shows the best compromise found, not the best that an expert could reach.

| Same recordings | Chosen | PocketSphinx | sherpa-onnx |
|---|---|---|---|
| Calls found, quiet | 98.4% | 76.3% | 46.6% |
| Calls found, noise at 10 dB | 92.4% | 62.9% | 38.7% |
| False alarms in continuous speech | 0.2 an hour | 1.5 an hour | 0 in 2 hours |
| Similar phrases taken for the call, of 1,324 | 21 | 140 | 4 |
| Processor use with sound, one core | 5 to 7% | 2.3% | 1.5% |

## Calls found

Two groups of voices, none of them used for training. "Natural" are ten computer voices of the Kokoro model and mixtures of them. "Speech programs" are 48 voices and speeds of espeak-ng, flite, pico and festival; most sound like old robots.

| Sound | Natural, careful | Natural, normal | Natural, easily | Speech programs, normal |
|---|---|---|---|---|
| Quiet | 96.6% | 98.4% | 99.2% | 52.1% |
| Noise 20 dB below the voice | 96.6% | 98.2% | 98.9% | 50.0% |
| Echoing room, noise at 15 dB | 91.3% | 95.8% | 97.1% | 41.7% |
| Noise at 10 dB | 87.4% | 92.4% | 93.9% | 36.5% |
| Noise at 5 dB | 70.5% | 74.7% | 78.4% | 24.0% |
| Noise as loud as the voice | 45.8% | 53.2% | 58.7% | 13.5% |
| Call and question in one breath | 85.8% | 90.8% | 92.5% | not measured |

- The noises were air conditioning, a vacuum cleaner, typing, doors, neighbours, a copy machine, an airport and people talking.
- ULTRON reacts at the end of the phrase, usually within a tenth of a second.
- The weak result with robot voices shows the limit: a voice very unlike the training voices may be missed.

## False alarms

| Sound | Length | Careful | Normal | Easily |
|---|---|---|---|---|
| People reading sentences, one after another | 7.1 h | 1 | 2 | 6 |
| People calling other assistants and objects | 1.8 h | 0 | 0 | 0 |
| Sounds of home and nature | 3.0 h | 0 | 0 | 1 |
| Noises | 0.7 h | 0 | 0 | 1 |
| Music, one song with singing | 0.25 h | 0 | 0 | 0 |
| Similar phrases such as "hey electron" and "ultra" | 1,324 phrases | 15 | 21 | 27 |

At normal sensitivity the wrong ones were mostly "hey ultra", "hey Elton", "OK Ultron" and "hey, I'll try on this". The name alone was not taken for the call. Films, television and Bangla speech were not measured.

## Does training with computer voices work for real people?

No recordings of people saying "Hey, ULTRON" exist, so the method was tested with two other phrases. Each was trained in the same way with 400 computer-made calls, and then tried with recordings of real people from the Picovoice benchmark.

| Phrase | Real recordings | Found, quiet | Found, noise at 10 dB | False alarms with 520 to 530 other words by people |
|---|---|---|---|---|
| "View glass" | 399 | 97.0% | 87.7% | 0 |
| "Smart mirror" | 369 | 99.7% | 94.0% | 0 |

This is good evidence for the method. It is not proof for every voice.

## How the limits were chosen

A call counts when two steps of 80 ms in a row reach the limit. The limit for normal sensitivity, 0.50, was chosen with the first half of the recordings. The second half, not used for that choice, gave 98.9% in quiet, 92.6% at 10 dB and 2 false alarms in 4.5 hours.

## Training

| | |
|---|---|
| Calls | 2,700 from 41 Kokoro voices and mixtures, 18 pronunciations including South Asian ones, 7 speeds; 6 versions of each with other rooms and noise |
| Other sound | 21.6 hours of people reading, 4 hours of similar phrases and sentences by computer voices, 5.9 hours of the call cut in half ("ultron" alone, "hey" with other words), 2.1 hours of noise |
| Network | 1,536 numbers in, layers of 32 and 16, one number out; 200 KB |
| Speech and noise | [MS-SNSD](https://github.com/microsoft/MS-SNSD): Edinburgh and Graz speech, Freesound (CC0) and DEMAND noise (CC BY-SA 3.0) |
| Computer voices | Kokoro-82M, Apache-2.0 |
| Only for testing, not in the program | Picovoice wake-word benchmark (Apache-2.0), ESC-50 (CC BY-NC), music samples of the librosa project |

Some speakers of the 3.3 hours in the second part of "people reading" also appear in the training speech, with other sentences. The first part, 3.8 hours, is the separate test set of MS-SNSD.

## Privacy

The chosen engine has no network code, no account and no telemetry. It runs in a process that refuses every connection. Linux itself also recorded every connection attempt of that process while it listened and heard the phrase: it contacted the sound system of the computer and nothing else. Sound is held as numbers for about two seconds and never written to the drive.

## Repeat it

The scripts are in `tools/wake`, all numbers in `docs/testing/results/wake.json`. A shorter version with 74 recordings runs with every test (`tests/integration/test_wake_engine.py`).
