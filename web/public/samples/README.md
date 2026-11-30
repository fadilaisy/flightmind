# Sample recording

`flightmind-sample-cat021.pcap` is a small ASTERIX CAT021 (ADS-B) recording for trying FlightMind without your own file. The Load page offers it as "Try a sample recording" and as a download.

It is **synthetic**. Every flight was made up by a script: no real recording, no OpenSky data, no real airline callsigns. It is free to share and reuse (CC0 1.0, public domain).

## What is in it

- About 15 minutes starting 2026-11-15 10:00:00 UTC, 6,576 packets, 750 kB.
- Little-endian classic pcap, Ethernet, IPv4/UDP, one stream (10.20.30.11:42001 to 10.20.30.12:8600), one CAT021 record per packet, SAC 0 and SIC 1.
- Time is in I021/073 and I021/075 (same value, 1/128 s LSB, time of day), as in `fixtures/adsb_sample_500.pcap`. The file has no I021/071.
- Eleven made-up flights near Jakarta Soekarno-Hatta (WIII), callsigns `DEMO101` to `DEMO111`, about one record per second each.

| Callsign | What happens | Event found |
| --- | --- | --- |
| DEMO102 | Two circuits in a right-hand holding pattern on the extended centreline of 25L, then descends | holding |
| DEMO103 | Approach to 25L, climbs away at about 260 ft above the threshold | go-around |
| DEMO104 | Arrival to 25R, squawks 7700 from 10:03:20 to 10:08:20 | squawk 7700 |
| DEMO101, DEMO107, DEMO109 | Normal arrivals | none |
| DEMO105, DEMO106, DEMO110 | Departures (DEMO110 turns left) | none |
| DEMO108, DEMO111 | High overflights | none |

## Regenerate

From the repository root, with the pipeline's dev extras installed (`aviconv-asterix`):

```
.venv\Scripts\python.exe scripts/make_sample_recording.py   # Windows
python scripts/make_sample_recording.py                       # any platform, venv active
```

The script uses no randomness, so it writes the same bytes every time. `services/pipeline/tests/test_sample_recording.py` fails when this file and the script disagree, and `test_sample_encoder.py` checks that the script's CAT021 encoder writes the same bytes as real records from `fixtures/adsb_sample_500.pcap`.
