import { describe, expect, it } from "vitest";
import { buildTrack3D, chooseExaggeration, formatAltTick, MAX_DROP_LINES } from "../src/domain/track3d";
import { runwayNearTrack } from "../src/domain/trackGeo";
import runwayText from "../src/geo/wiii-runway.geojson?raw";
import { makeTrack } from "./helpers/makeTrack";

const event = {
  type: "go_around" as const,
  start_ts: "2026-10-13T08:20:00Z",
  end_ts: "2026-10-13T08:40:00Z",
  raw_refs: ["rec01:1300", "rec01:1301"],
};

describe("track3d", () => {
  it("builds the geometry for 5,000 points in under 50 ms", () => {
    const points = makeTrack(5000);
    buildTrack3D(points, event); // warm up
    // Best of five, so a busy machine running other test files does not fail the budget.
    let ms = Infinity;
    let t = buildTrack3D(points, event);
    for (let r = 0; r < 5; r++) {
      const t0 = performance.now();
      t = buildTrack3D(points, event);
      ms = Math.min(ms, performance.now() - t0);
    }
    expect(t.pointGeometry.getAttribute("position").count).toBe(t.pointIndex.length);
    expect(t.pointIndex.length).toBeLessThan(5000); // points without altitude have no vertex
    expect(t.groundGeometry.getAttribute("position").count).toBe(5000);
    expect(ms).toBeLessThan(50);
  });

  it("scales altitude so the track keeps a readable height, and reports the factor", () => {
    expect(chooseExaggeration(12000, 900)).toBe(5);
    expect(chooseExaggeration(12000, 0)).toBe(1);
    expect(chooseExaggeration(1000, 9000)).toBe(1);
  });

  it("draws no line across a point with no altitude", () => {
    const points = makeTrack(5).map((p, i) => ({ ...p, alt_ft: i === 2 ? null : 1000 }));
    const t = buildTrack3D(points, event);
    // 5 points, one without altitude: segments 0-1 and 3-4 only.
    expect(t.lineGeometry.attributes.instanceStart.count).toBe(2);
  });

  it("draws at most about 60 drop lines", () => {
    const t = buildTrack3D(makeTrack(5000), event);
    expect(t.dropGeometry.getAttribute("position").count).toBeLessThanOrEqual(MAX_DROP_LINES * 2);
    expect(t.dropGeometry.getAttribute("position").count).toBeGreaterThan(0);
    const few = buildTrack3D(makeTrack(10).map((p) => ({ ...p, alt_ft: 1000 })), event);
    expect(few.dropGeometry.getAttribute("position").count).toBe(20);
  });

  it("formats altitude ticks in ft", () => {
    expect(formatAltTick(0)).toBe("0 ft");
    expect(formatAltTick(2000)).toBe("2k ft");
    expect(formatAltTick(1500)).toBe("1.5k ft");
  });
});

describe("framing", () => {
  it("keeps the track and the altitude axis inside the frame", async () => {
    const { frameTrack, fitDistance } = await import("../src/domain/track3d");
    const t = buildTrack3D(makeTrack(500), event);
    const f = frameTrack(t);
    const inside = (x: number, y: number, z: number) =>
      Math.hypot(x - f.center[0], y - f.center[1], z - f.center[2]) <= f.radius;
    for (let i = 0; i < 500; i++) expect(inside(t.world[i * 3], t.world[i * 3 + 1], t.world[i * 3 + 2])).toBe(true);
    expect(inside(t.axisX, 0, t.axisZ)).toBe(true);
    expect(inside(t.axisX, t.axisHeight, t.axisZ)).toBe(true);
    expect(fitDistance(f.radius, 32, 1.6)).toBeGreaterThan(f.radius);
  });

  it("includes a runway near the track and ignores a far one", async () => {
    const { frameTrack } = await import("../src/domain/track3d");
    const t = buildTrack3D(makeTrack(200), event);
    const base = frameTrack(t);
    const far = frameTrack(t, [[1e7, 1e7]]);
    expect(far.radius).toBeCloseTo(base.radius, 5);
    const near = frameTrack(t, [[t.world[0] + 400, t.world[2] - 400]]);
    expect(near.radius).toBeGreaterThanOrEqual(base.radius);
  });
});

describe("runway and window rules", () => {
  const runway = JSON.parse(runwayText);
  it("draws the WIII runway only when the track is within 50 km", () => {
    const near = makeTrack(50); // near Jakarta
    const far = near.map((p) => ({ ...p, lat: p.lat + 3.5 })); // about 390 km away
    expect(runwayNearTrack(near, runway)).toBe(true);
    expect(runwayNearTrack(far, runway)).toBe(false);
  });

  it("frames the flagged window before the whole track", async () => {
    const { frameTrack, frameWindow } = await import("../src/domain/track3d");
    const t = buildTrack3D(makeTrack(2000), event);
    expect(t.windowIndex.length).toBeGreaterThan(0);
    expect(frameWindow(t).radius).toBeLessThan(frameTrack(t).radius);
  });

  it("keeps the altitude axis and its label room inside the flagged-window frame", async () => {
    const { frameWindow, axisFor } = await import("../src/domain/track3d");
    const t = buildTrack3D(makeTrack(2000), event);
    expect(t.windowIndex.length).toBeGreaterThan(0);
    const f = frameWindow(t);
    const ax = axisFor(t, true);
    const inBox = (x: number, y: number, z: number) =>
      x >= f.min[0] && x <= f.max[0] && y >= f.min[1] && y <= f.max[1] && z >= f.min[2] && z <= f.max[2];
    expect(inBox(ax.x, 0, ax.z)).toBe(true);
    expect(inBox(ax.x, ax.height, ax.z)).toBe(true);
    expect(ax.x - f.min[0]).toBeGreaterThan(0); // not on the edge: room for the tick labels
    for (const i of t.windowIndex) expect(inBox(t.world[i * 3], t.world[i * 3 + 1], t.world[i * 3 + 2])).toBe(true);
    // The axis stands next to the window, not at the far corner of the whole track.
    expect(ax.height).toBeLessThanOrEqual(t.axisHeight);
    expect(ax.maxFt % t.tickStepFt).toBe(0);
  });

  it("uses the track axis for the whole-track frame and when no point is flagged", async () => {
    const { axisFor } = await import("../src/domain/track3d");
    const t = buildTrack3D(makeTrack(200), event);
    expect(axisFor(t, false)).toEqual({ x: t.axisX, z: t.axisZ, height: t.axisHeight, maxFt: t.maxAltFt });
    const none = buildTrack3D(makeTrack(200), { ...event, start_ts: "2000-01-01T00:00:00Z", end_ts: "2000-01-01T00:01:00Z" });
    expect(none.windowIndex.length).toBe(0);
    expect(axisFor(none, true).x).toBe(none.axisX);
  });
});