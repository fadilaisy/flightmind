# Requirements: sample-recording

Hackathon judges must be able to try the real upload without owning an ASTERIX CAT021 file. The Load page offers a small synthetic recording that goes through the same upload, scan and processing as a file the analyst drops.

## R1 Synthetic sample
The repo ships `web/public/samples/flightmind-sample-cat021.pcap`. It is fully synthetic: made-up flights near Jakarta Soekarno-Hatta (WIII), fictional callsigns (`DEMO101` and up), no real recording and no OpenSky data. It is free to share (CC0). It is under 4.5 MB (aim for about 1 MB).

## R2 Worth looking at
Processing the sample gives exactly one go-around, one holding pattern and one 7700 emergency squawk, each on a known aircraft, plus a handful of ordinary arrivals and departures.

## R3 Same format as a real recording
Little-endian classic pcap, Ethernet, IPv4/UDP, one stream, one CAT021 record per packet, about 1 Hz per aircraft, starting 2026-11-15 10:00:00 UTC, about 15 minutes. Records carry the same items and encodings as `fixtures/adsb_sample_500.pcap`, SAC 0 and SIC 1, private IP addresses.

## R4 Reproducible
`scripts/make_sample_recording.py` regenerates the file byte for byte. A test fails when the committed file and the generator disagree.

## R5 Try it button
On the Load page, in the choose phase, under the drop zone: a button "Try a sample recording" that fetches the bundled file and passes it to `pick(file)`, the same path as a dropped file. While it loads the button shows a loading state. A failed fetch shows the existing failed state with a clear message.

## R6 Download link
A link "Download the sample (.pcap, <size>)" with the `download` attribute, so a judge can drop the file by hand. The size is the real size.

## R7 Disclosure
A short line says the sample is synthetic: made-up flights near Jakarta Soekarno-Hatta, generated for this demo.

## R8 Wording
Sentence case, plain wording, all text in `web/src/strings.ts` (`.kiro/steering/ui.md`).

## Out of scope
Changes to the upload, API or pipeline code. The sample must go through them unchanged.
