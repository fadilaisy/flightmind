import type { RawRecord } from "../api/types";

export interface PreviewRow {
  rawRef: string;
  time: string;
  target: string;
  callsign: string;
  lat: string;
  lon: string;
  height: string;
}

const DASH = "\u2014";

function str(v: unknown): string {
  return typeof v === "string" && v !== "" ? v : DASH;
}

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function feet(v: number): string {
  return `${Math.round(v).toLocaleString("en-US")} ft`;
}

/**
 * One row of the decoded preview table. The APIs send flat keys (ts, icao24, callsign, lat, lon,
 * geo_alt_ft, baro_alt_ft); the I021/... keys are a fallback. A missing item shows a dash, never a guess.
 */
export function previewRow(r: RawRecord): PreviewRow {
  const d = (r.decoded ?? {}) as Record<string, unknown>;
  const pos = d["I021/130"] as { lat?: unknown; lon?: unknown } | undefined;
  const lat = num(d["lat"]) ?? num(pos?.lat);
  const lon = num(d["lon"]) ?? num(pos?.lon);
  const geo = num(d["geo_alt_ft"]);
  const baro = num(d["baro_alt_ft"]);
  const legacy = num(d["I021/140"]);
  let height = DASH;
  if (geo !== null) height = feet(geo);
  else if (baro !== null) height = `${feet(baro)} (baro)`;
  else if (legacy !== null) height = feet(legacy);
  const pick = (flat: string, legacyKey: string): string => {
    const a = str(d[flat]);
    return a !== DASH ? a : str(d[legacyKey]);
  };
  return {
    rawRef: r.raw_ref,
    time: pick("ts", "I021/071"),
    target: pick("icao24", "I021/080"),
    callsign: pick("callsign", "I021/170"),
    lat: lat !== null ? lat.toFixed(5) : DASH,
    lon: lon !== null ? lon.toFixed(5) : DASH,
    height,
  };
}

/** "99.9%" for a share, "100%" for a full one. */
export function percent(p: number): string {
  return `${Number.isInteger(p) ? p : p.toFixed(1)}%`;
}

/** "sample of 5,000 records", or "first 8 records" when every record counted. */
export function qualityScope(sampleSize: number | undefined): string | null {
  return sampleSize === undefined ? null : `sample of ${sampleSize.toLocaleString("en-US")} records`;
}
