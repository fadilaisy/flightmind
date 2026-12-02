// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Api } from "../src/api/client";
import type { Recording } from "../src/api/uploadTypes";
import { STR } from "../src/strings";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function rec(over: Partial<Recording> = {}): Recording {
  return {
    id: "rready0001", filename: "ready.pcap", size_bytes: 1000, bytes_received: 1000, part_size_bytes: 4_000_000, format: "pcap",
    status: "ready", progress: null, error: null, record_count: 10, event_count: 0, first_ts: null, last_ts: null,
    created_at: "2026-12-01T07:00:00Z", streams: [], ...over,
  };
}

const fake = {
  listRecordings: vi.fn(async () => [rec()]),
  getRecording: vi.fn(async () => rec()),
  events: vi.fn(async () => []),
  meta: vi.fn(async () => ({ mode: "replay", sim_time: "2026-12-01T08:00:00Z", recordings: [], airports: [] })),
};

vi.mock("../src/api/client", async (orig) => ({
  ...(await orig<typeof import("../src/api/client")>()),
  createApi: () => fake as unknown as Api,
}));

const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

async function open(search: string) {
  window.history.replaceState(null, "", `/${search}`);
  const { App } = await import("../src/App");
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  act(() => root.render(<App />));
  await flush();
  await flush();
  return { host, done: () => act(() => root.unmount()) };
}

describe("App landing", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.matchMedia ??= ((q: string) => ({
      matches: false, media: q, onchange: null,
      addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false,
    })) as unknown as typeof window.matchMedia;
  });
  afterEach(() => { document.body.innerHTML = ""; });

  it("shows the Load page, not a ready recording, when the URL has no ?recording=", async () => {
    const { host, done } = await open("");
    expect(host.textContent).toContain(STR.sampleTry);
    expect(window.location.search).not.toContain("recording=");
    expect(fake.getRecording).not.toHaveBeenCalled();
    done();
  });

  it("still opens the recording named in ?recording=", async () => {
    const { host, done } = await open("?recording=rready0001&tab=events");
    expect(fake.getRecording).toHaveBeenCalledWith("rready0001");
    expect(host.textContent).not.toContain(STR.sampleTry);
    expect(window.location.search).toContain("recording=rready0001");
    done();
  });
});
