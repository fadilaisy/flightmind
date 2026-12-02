import type { Feature, FeatureCollection, LineString, Point } from "geojson";
import type { FlightEvent, Track } from "../api/types";
import { pointStyle, styleColor } from "./pointStyle";

type TrackPoint = Track["points"][number];

/** One GeoJSON point per track point, with its style and colour. Coordinates are [lon, lat]. */
export function trackPoints(points: TrackPoint[], event: FlightEvent): FeatureCollection<Point> {
  return {
    type: "FeatureCollection",
    features: points.map((p, i): Feature<Point> => {
      const style = pointStyle(p, event);
      return {
        type: "Feature",
        geometry: { type: "Point", coordinates: [p.lon, p.lat] },
        properties: { index: i, style, color: styleColor(style, event.type), raw_ref: raw(p), ts: p.ts },
      };
    }),
  };
}

function raw(p: TrackPoint): string {
  return p.raw_ref;
}

export function trackLine(points: TrackPoint[]): Feature<LineString> {
  return {
    type: "Feature",
    properties: {},
    geometry: { type: "LineString", coordinates: points.map((p) => [p.lon, p.lat]) },
  };
}

export type Bounds = [[number, number], [number, number]];

/** Bounds of the points that are not plain "kept". Falls back to all points. Null for no points. */
export function windowBounds(points: TrackPoint[], event: FlightEvent): Bounds | null {
  const inside = points.filter((p) => pointStyle(p, event) !== "kept");
  const use = inside.length > 0 ? inside : points;
  if (use.length === 0) return null;
  const lons = use.map((p) => p.lon);
  const lats = use.map((p) => p.lat);
  return [
    [Math.min(...lons), Math.min(...lats)],
    [Math.max(...lons), Math.max(...lats)],
  ];
}

/** The runway is part of the fit only when it is this close to the track. */
export const RUNWAY_NEAR_KM = 50;

function haversineKm(lon1: number, lat1: number, lon2: number, lat2: number): number {
  const rad = Math.PI / 180;
  const dLat = (lat2 - lat1) * rad;
  const dLon = (lon2 - lon1) * rad;
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLon / 2) ** 2;
  return 12742 * Math.asin(Math.min(1, Math.sqrt(a)));
}

/** Runway line coordinates, [lon, lat]. */
export function runwayCoordinates(runway: FeatureCollection): [number, number][] {
  const out: [number, number][] = [];
  for (const f of runway.features) {
    if (f.geometry.type !== "LineString") continue;
    for (const [lon, lat] of f.geometry.coordinates) out.push([lon, lat]);
  }
  return out;
}

/** True when some runway point is within maxKm of some track point. Shared by the map and the 3D view. */
export function runwayNearTrack(points: TrackPoint[], runway: FeatureCollection, maxKm: number = RUNWAY_NEAR_KM): boolean {
  const rw = runwayCoordinates(runway);
  return points.some((p) => rw.some(([lon, lat]) => haversineKm(p.lon, p.lat, lon, lat) <= maxKm));
}

/** Bounds of every track point, plus the runway when it is within RUNWAY_NEAR_KM of the track. Null when there are no points. */
export function trackFitBounds(points: TrackPoint[], runway: FeatureCollection): Bounds | null {
  if (points.length === 0) return null;
  const lons = points.map((p) => p.lon);
  const lats = points.map((p) => p.lat);
  if (runwayNearTrack(points, runway)) {
    for (const [lon, lat] of runwayCoordinates(runway)) {
      lons.push(lon);
      lats.push(lat);
    }
  }
  return [
    [Math.min(...lons), Math.min(...lats)],
    [Math.max(...lons), Math.max(...lats)],
  ];
}

export type FitMode = "window" | "track";

/** The bounds the map fits for a mode. "window" is the flagged window, "track" is the whole track. */
export function fitBoundsFor(mode: FitMode, points: TrackPoint[], event: FlightEvent, runway: FeatureCollection): Bounds | null {
  return mode === "track" ? trackFitBounds(points, runway) : windowBounds(points, event);
}
/** The part of the track inside the flagged window, as a line. Empty when no point is inside. */
export function windowLine(points: TrackPoint[], event: FlightEvent): Feature<LineString> {
  const coordinates = points.filter((p) => pointStyle(p, event) !== "kept").map((p) => [p.lon, p.lat]);
  return { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates } };
}
