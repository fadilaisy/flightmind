// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";
import type { Api } from "../src/api/client";
import { EventPanel } from "../src/components/EventPanel";
import type { EventDetail } from "../src/api/types";
import mini from "./fixtures/mini.json";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function askAndRender(reply: unknown) {
  const ask = vi.fn().mockResolvedValue(reply);
  const api = { ask } as unknown as Api;
  const event = { ...mini.events[0], reviewed: false } as unknown as EventDetail;
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(
      <EventPanel api={api} event={event} state="to_review" points={null} onSetState={() => {}} onOpenRecord={() => {}} onOpenEvent={() => {}} onClose={() => {}} />,
    );
  });
  const fold = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("Ask about this event"))!;
  await act(async () => fold.click());
  const input = host.querySelector<HTMLInputElement>("input")!;
  await act(async () => {
    const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
    set.call(input, "Why?");
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => {
    host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
  });
  return { host, root };
}

describe("not_enough_evidence answers", () => {
  it("shows the badge, the cited sentence and its chips when answer_md is set", async () => {
    const { host, root } = await askAndRender({
      status: "not_enough_evidence",
      answer_md: "The records show no descent below 2,000 ft.",
      citations: [{ kind: "cat021_record", id: "rec1:42" }],
    });
    const text = host.textContent ?? "";
    expect(text).toContain("Not enough evidence.");
    expect(text).toContain("The records show no descent below 2,000 ft.");
    expect(text.indexOf("Not enough evidence.")).toBeLessThan(text.indexOf("The records show no descent"));
    expect(host.querySelector('div[style*="pre-wrap"]')).not.toBeNull();
    expect(host.querySelector('button[title="Open record rec1:42"]')).not.toBeNull();
    act(() => root.unmount());
  });

  it("shows only the badge when answer_md is empty or missing", async () => {
    const { host, root } = await askAndRender({ status: "not_enough_evidence", answer_md: "", citations: [] });
    expect(host.textContent).toContain("Not enough evidence.");
    expect(host.querySelector('div[style*="pre-wrap"]')).toBeNull();
    act(() => root.unmount());
  });
});
