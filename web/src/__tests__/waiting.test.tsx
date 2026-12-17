// covers: SPEC-008-R9
import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Waiting } from "../Waiting";
import { thalamAdapter } from "../adapter";

const enc = new TextEncoder();
const NOTICE = "Proposal 409 for payments-gw 3.3.0: approved and done.";

function jsonReply(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status });
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("Waiting", () => {
  it("says it is waiting for the proposal, polls every 5 s, shows the notice and stops", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonReply({ text: "" }))
      .mockResolvedValueOnce(jsonReply({ text: NOTICE }));
    vi.stubGlobal("fetch", fetchMock);
    const { container } = render(<Waiting proposal={409} />);
    expect(container.textContent).toBe("Waiting for approval of proposal 409");
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(container.textContent).toBe("Waiting for approval of proposal 409");
    expect(fetchMock).toHaveBeenCalledWith("/api/thread/web/notice", { credentials: "same-origin" });
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(container.textContent).toBe(NOTICE);
    await act(() => vi.advanceTimersByTimeAsync(30000));
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("renders text only: markup in a notice is shown, never created", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonReply({ text: "<img src=x onerror=1>" })));
    const { container } = render(<Waiting proposal={1} />);
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toBe("<img src=x onerror=1>");
  });

  it("keeps waiting through an error and stops polling when it is unmounted", async () => {
    const fetchMock = vi.fn()
      .mockRejectedValueOnce(new Error("down"))
      .mockResolvedValue(jsonReply({ text: "" }));
    vi.stubGlobal("fetch", fetchMock);
    const { container, unmount } = render(<Waiting proposal={7} />);
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(container.textContent).toBe("Waiting for approval of proposal 7");
    unmount();
    await act(() => vi.advanceTimersByTimeAsync(20000));
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("the adapter and the waiting event", () => {
  it("tells the page which proposal the chat is waiting for", async () => {
    const body = "event: facts\ndata: {\"title\":\"t\",\"lines\":[],\"notes\":[]}\n\n" +
      "event: waiting\ndata: {\"proposal\":409,\"thread\":\"web\"}\n\nevent: done\ndata: {}\n\n";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(enc.encode(body))));
    const seen: number[] = [];
    const gen = thalamAdapter(() => "c", (n) => seen.push(n)).run({
      messages: [{ role: "user", content: [{ type: "text", text: "file it" }] }],
      abortSignal: new AbortController().signal,
    } as never) as AsyncGenerator<unknown>;
    for await (const _ of gen) void _;
    expect(seen).toEqual([409]);
  });
});
