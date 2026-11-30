// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Api } from "../src/api/client";
import type { Recording } from "../src/api/uploadTypes";
import { SAMPLE_BYTES, SAMPLE_FILENAME, SAMPLE_URL } from "../src/domain/sample";
import { formatSize } from "../src/domain/upload";
import { STR } from "../src/strings";
import { LoadView } from "../src/views/LoadView";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function rec(over: Partial<Recording> = {}): Recording {
  return {
    id: "rsample0001", filename: SAMPLE_FILENAME, size_bytes: SAMPLE_BYTES, bytes_received: 0, part_size_bytes: 4_000_000, format: "pcap",
    status: "uploading", progress: null, error: null, record_count: null, event_count: null, first_ts: null, last_ts: null,
    created_at: "2026-11-26T07:00:00Z", streams: [], ...over,
  };
}

/** The first four bytes of a classic little-endian pcap, then zeros up to the real size. */
function pcapBytes(size = SAMPLE_BYTES): Uint8Array<ArrayBuffer> {
  const bytes = new Uint8Array(new ArrayBuffer(size));
  bytes.set([0xd4, 0xc3, 0xb2, 0xa1]);
  return bytes;
}

const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const click = (el: Element | null | undefined) => act(async () => void el?.dispatchEvent(new MouseEvent("click", { bubbles: true })));
const button = (el: HTMLElement, text: string) => [...el.querySelectorAll("button")].find((b) => b.textContent === text) ?? null;

function makeApi() {
  return {
    listRecordings: vi.fn(async () => []),
    createRecording: vi.fn(async () => rec()),
    uploadPart: vi.fn(async () => {}),
    completeRecording: vi.fn(async () => rec({ status: "scanning" })),
    getRecording: vi.fn(async () => rec({ status: "scanned", bytes_received: SAMPLE_BYTES })),
  };
}

async function mount(api = makeApi()) {
  const el = document.createElement("div");
  document.body.appendChild(el);
  const root = createRoot(el);
  await act(async () => {
    root.render(<LoadView api={api as unknown as Api} onReady={() => {}} onScanned={() => {}} onReset={() => {}} />);
  });
  await flush();
  return { el, api, unmount: () => act(async () => root.unmount()) };
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

describe("Load page, sample recording", () => {
  it("shows the button, the download link and the synthetic note in the choose phase", async () => {
    const { el, unmount } = await mount();
    expect(button(el, STR.sampleTry)).toBeTruthy();
    const link = el.querySelector("a[download]") as HTMLAnchorElement;
    expect(link.getAttribute("download")).toBe(SAMPLE_FILENAME);
    expect(link.getAttribute("href")).toBe(SAMPLE_URL);
    expect(SAMPLE_URL.endsWith(`samples/${SAMPLE_FILENAME}`)).toBe(true);
    expect(link.textContent).toBe(`Download the sample (.pcap, ${formatSize(SAMPLE_BYTES)})`);
    expect(el.textContent).toContain("synthetic");
    expect(el.textContent).toContain("Jakarta Soekarno-Hatta");
    // Under the drop zone, not inside it.
    expect(el.querySelector(".dropzone")?.contains(link)).toBe(false);
    await unmount();
  });

  it("does not show them in the compact drop zone of the header panel", async () => {
    const { DropZone } = await import("../src/components/DropZone");
    const el = document.createElement("div");
    const root = createRoot(el);
    await act(async () => root.render(<DropZone compact onFile={() => {}} />));
    expect(el.querySelector("a[download]")).toBeNull();
    expect(button(el, STR.sampleTry)).toBeNull();
    await act(async () => root.unmount());
  });

  it("fetches the bundled file and starts the same upload as a dropped file", async () => {
    let release: (r: Response) => void = () => {};
    const fetchMock = vi.fn(() => new Promise<Response>((r) => (release = r)));
    vi.stubGlobal("fetch", fetchMock);
    const { el, api, unmount } = await mount();

    await click(button(el, STR.sampleTry));
    expect(fetchMock).toHaveBeenCalledWith(SAMPLE_URL);
    // Loading state while the file is on its way.
    const busy = button(el, STR.sampleLoading);
    expect(busy?.disabled).toBe(true);
    expect(busy?.getAttribute("aria-busy")).toBe("true");
    expect(api.createRecording).not.toHaveBeenCalled();

    await act(async () => release(new Response(pcapBytes())));
    await flush();
    await flush();

    expect(api.createRecording).toHaveBeenCalledWith({ filename: SAMPLE_FILENAME, size_bytes: SAMPLE_BYTES });
    expect(api.uploadPart).toHaveBeenCalledTimes(1);
    const [id, n, part] = api.uploadPart.mock.calls[0] as unknown as [string, number, Blob];
    expect([id, n, part.size]).toEqual(["rsample0001", 0, SAMPLE_BYTES]);
    expect(api.completeRecording).toHaveBeenCalledWith("rsample0001");
    expect(el.querySelector(".dropzone.working")).toBeTruthy();
    expect(el.textContent).toContain(SAMPLE_FILENAME);
    await unmount();
  });

  it("shows the failed state when the file cannot be fetched", async () => {
    for (const answer of [
      () => Promise.reject(new TypeError("Failed to fetch")),
      () => Promise.resolve(new Response("not here", { status: 404 })),
      // A dev server answers a missing file with the HTML page.
      () => Promise.resolve(new Response("<!doctype html><html></html>", { status: 200 })),
    ]) {
      vi.stubGlobal("fetch", vi.fn(answer));
      const { el, api, unmount } = await mount();
      await click(button(el, STR.sampleTry));
      await flush();
      expect(el.querySelector('[role="alert"]')).toBeTruthy();
      expect(el.textContent).toContain(STR.uploadFailed);
      expect(el.textContent).toContain(STR.sampleFailed);
      expect(button(el, STR.tryAnotherFile)).toBeTruthy();
      expect(api.createRecording).not.toHaveBeenCalled();
      await unmount();
      document.body.innerHTML = "";
    }
  });
});
