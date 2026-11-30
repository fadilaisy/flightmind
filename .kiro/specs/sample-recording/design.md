# Design: sample-recording

## Generator (`scripts/make_sample_recording.py`)
- Deterministic: no randomness, fixed start time, writes `web/public/samples/flightmind-sample-cat021.pcap`.
- Each aircraft follows a scripted profile (arrival, departure, go-around, holding, emergency, overflight) sampled once per second. Runway geometry comes from the WIII runways in `services/pipeline/flightmind_pipeline/geo.py`, so the go-around fires on a 25L approach and the holding racetrack sits on its extended centreline.
- `encode_report(...)` turns one aircraft state into the hex of each CAT021 item (scalings as in the real fixture), then `aviconv_asterix.encode_records` writes the FSPEC and the record, and `encode_block` frames it. Items: I010, I040, I130, I080, I073, I075, I140, I090, I210, I070, I145, I200, I155, I160, I170, I020, I146, I132.
- Regenerate from the repository root: `python scripts/make_sample_recording.py` (any platform, venv active; Windows: `.venv\Scripts\python.exe scripts/make_sample_recording.py`).
- pcap: same file header as the fixture, Ethernet, IPv4 with header checksum, UDP with checksum, one source ip:port to one destination ip:port.

## Scenario (all on runways 25L and 25R)
| Callsign | What it does | Detector |
| --- | --- | --- |
| DEMO101, DEMO107, DEMO109 | arrivals, normal descent | none |
| DEMO102 | enters a right-hand racetrack, 2 circuits, then descends | holding |
| DEMO103 | 3 degree approach to 25L, climbs away at about 250 ft | go-around |
| DEMO104 | arrival, squawk 7700 for 5 minutes | squawk 7700 |
| DEMO105, DEMO106, DEMO110 | departures | none |
| DEMO108 | high overflight | none |

## Tests (`services/pipeline/tests/test_sample_recording.py`)
- Encoder: records of the real fixture, rebuilt from the independent Croatia Control JSON values, re-encode to the original bytes.
- Regeneration is byte-identical to the committed file; `walk_pcap` reads it; one UDP stream.
- Decode with aviconv, build `Point`s with the field meaning of `points.py`, run the three detectors, expect exactly one event each on the intended aircraft. The aviconv parts are skipped locally when it is not installed, and fail when the `CI` environment variable is set.

## Web
- `LoadView` choose phase: a secondary button and a download link under the drop zone, using `fbtn` classes and existing variables. Text in `STR`; size through `formatSize`.
- Click: loading state, `fetch(BASE_URL + "samples/flightmind-sample-cat021.pcap")`, wrap in `File`, call `pick(file)`. A failed fetch goes to the failed state.
- The file is in `web/public/`, so Vite copies it to `web/dist/samples/`.
