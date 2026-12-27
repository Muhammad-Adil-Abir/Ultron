# Release checklist

A release needs three separate yeses from the owner: that the program is ready, that the repository contents may be public, and that it may be published.

## 1. Done in the workspace

- [x] All code is written, with no placeholder controls
- [x] Style, type and layer checks pass
- [x] Automated tests pass on Linux and with Windows files under Wine
- [x] The package is built from locked, fingerprinted parts
- [x] The packaged `ULTRON.exe` passes its own self-test
- [x] Pilot is available only because its safety tests are recorded as passed
- [x] English and Bangla manuals cover the same sections and warnings
- [x] Licence register, licence texts and SBOM
- [x] No key, private path or oversized file in the repository

## 2. Needs a real Windows PC

- [ ] Start on clean Windows 11 and Windows 10, as a standard user (T-05, T-44)
- [ ] Real USB drive: start time, speed, safe removal, sudden removal with a test copy (T-19, T-43)
- [ ] Speed test with the recommended model (T-18)
- [ ] Scored conversations in English and Bangla with the recommended model (T-28)
- [ ] Real microphone and speaker, and the microphone record in Windows settings (T-33, T-34)
- [ ] “Hey, ULTRON” by a real person with a real microphone: 50 calls, and one evening of normal talk and television
- [ ] Voice Mode through sleep, wake-up and a locked PC (T-55), and the tray icon
- [ ] Processor use of the listening process (T-58)
- [ ] Windows display scaling at 100, 150 and 200%, and Narrator (T-09, T-12)
- [ ] Record of connections in Local AI mode with a Windows tool (T-20)
- [ ] Eight-hour session (T-45)
- [ ] Antivirus and SmartScreen behaviour

## 3. Needs accounts and keys

- [ ] One short test with each cloud provider (T-21, T-24)
- [ ] Speech to text and speech output, in English and Bangla

## 4. Decisions of the owner

- [ ] Licence ([proposal](LICENSE_DECISION.md))
- [ ] Public name, after a trademark check. This also decides the wake phrase, which was trained for “Hey, ULTRON”
- [ ] The look: the reference picture shows another project's window. See [the look](LICENSE_DECISION.md#the-look)
- [ ] A written answer from the openWakeWord author about the feature networks. See [duties](LICENSE_DECISION.md#duties-that-apply-in-any-case)
- [ ] Code signing certificate. Without one, Windows shows a warning and Smart App Control blocks ULTRON
- [ ] A contact address for security reports in `SECURITY.md`
- [ ] A native reader checks the Bangla manual
- [ ] Repository public, and release published

## 5. On the day

- [ ] Build again from the tagged commit, and compare `SHA256SUMS.txt`
- [ ] Run `tools/check_repository.py` and `pip-audit`
- [ ] Publish the ZIPs together with `SHA256SUMS.txt`
- [ ] Install from the public download once, exactly as the manual says
