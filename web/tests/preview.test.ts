import { describe, expect, it } from "vitest";
import { previewRow } from "../src/domain/preview";
import type { RawRecord } from "../src/api/types";

const rec = (decoded: Record<string, unknown>): RawRecord =>
  ({ raw_ref: "f1:7", decoded }) as unknown as RawRecord;

describe("previewRow", () => {
  it("reads the flat keys the API sends", () => {
    const row = previewRow(
      rec({ icao24: "8A0F21", callsign: "GIA123", ts: "2026-11-14T03:00:00Z", lat: -6.1156, lon: 106.7959, baro_alt_ft: 3000, squawk: "2000" }),
    );
    expect(row).toEqual({
      rawRef: "f1:7",
      time: "2026-11-14T03:00:00Z",
      target: "8A0F21",
      callsign: "GIA123",
      lat: "-6.11560",
      lon: "106.79590",
      height: "3,000 ft (baro)",
    });
  });

  it("prefers geo_alt_ft over baro_alt_ft", () => {
    expect(previewRow(rec({ geo_alt_ft: 3100, baro_alt_ft: 3000 })).height).toBe("3,100 ft");
  });

  it("falls back to the I021 keys", () => {
    const row = previewRow(
      rec({ "I021/071": "03:00:00", "I021/080": "8A0F21", "I021/170": "GIA123", "I021/130": { lat: -6.1156, lon: 106.7959 }, "I021/140": 3000 }),
    );
    expect(row).toMatchObject({ time: "03:00:00", target: "8A0F21", callsign: "GIA123", lat: "-6.11560", lon: "106.79590", height: "3,000 ft" });
  });

  it("shows dashes for an empty decoded object", () => {
    const d = "\u2014";
    expect(previewRow(rec({}))).toEqual({ rawRef: "f1:7", time: d, target: d, callsign: d, lat: d, lon: d, height: d });
  });
});
