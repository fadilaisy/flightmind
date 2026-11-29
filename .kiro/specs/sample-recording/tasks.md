# Tasks: sample-recording

- [x] 0. Spec
  - Files: `.kiro/specs/sample-recording/`
  - Reqs: R1 to R8

- [x] 1. Generator and sample file
  - Files: `scripts/make_sample_recording.py`, `web/public/samples/flightmind-sample-cat021.pcap`, `web/public/samples/README.md`
  - Check: deterministic output, about 1 MB, same pcap framing and CAT021 items as the fixture.
  - Reqs: R1, R3, R4

- [x] 2. Pipeline test for the sample
  - Files: `services/pipeline/tests/test_sample_recording.py`
  - Check: encoder reproduces real fixture bytes; regeneration is byte-identical; one UDP stream; one go-around, one holding, one 7700 on the intended aircraft.
  - Reqs: R2, R3, R4

- [x] 3. Load page UI
  - Files: `web/src/views/LoadView.tsx`, `web/src/strings.ts`, `web/src/styles/`, `web/tests/loadSample.test.tsx`
  - Check: button and link render in the choose phase; click starts the same upload as a dropped file; fetch failure shows the failed state; `npx vitest run` and `npm run build` pass and `web/dist/samples/` has the file.
  - Reqs: R5, R6, R7, R8

- [ ] 4. Docs
  - Files: `README.md`
  - Check: "Try it without your own file" note.
  - Reqs: R1, R5
