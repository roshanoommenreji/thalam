// covers: SPEC-005-R11
import { afterEach, describe, expect, it, vi } from "vitest";
import { NO_ANSWER, SESSION_ENDED, formatFacts, readEvents, thalamAdapter } from "../adapter";

const enc = new TextEncoder();

function streamOf(bytes: Uint8Array, size: number): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(controller) {
      for (let i = 0; i < bytes.length; i += size) controller.enqueue(bytes.slice(i, i + size));
      controller.close();
    },
  });
}

async function collect(body: ReadableStream<Uint8Array>) {
  const out = [];
  for await (const e of readEvents(body)) out.push(e);
  return out;
}

const wire = (...events: [string, object][]) =>
  events.map(([k, d]) => `event: ${k}\ndata: ${JSON.stringify(d)}\n\n`).join("");

describe("readEvents", () => {
  it("parses events split at any byte boundary, including inside a UTF-8 character", async () => {
    const text = wire(["screen", { notice: "" }], ["summary", { text: "വിടുതൽ ✓ ok" }], ["done", {}]);
    const bytes = enc.encode(text);
    for (const size of [1, 2, 3, 7, 1000]) {
      const events = await collect(streamOf(bytes, size));
      expect(events.map((e) => e.kind)).toEqual(["screen", "summary", "done"]);
      expect(events[1].data.text).toBe("വിടുതൽ ✓ ok");
    }
  });
});

function reply(body: string, status = 200): Response {
  return new Response(streamOf(enc.encode(body), 5), { status });
}

async function run(response: Response) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));
  const adapter = thalamAdapter(() => "csrf-1");
  const gen = adapter.run({
    messages: [{ role: "user", content: [{ type: "text", text: "hi" }] }],
    abortSignal: new AbortController().signal,
  } as never) as AsyncGenerator<{ content: { text: string }[] }>;
  const yields = [];
  for await (const y of gen) yields.push(y);
  return yields;
}

afterEach(() => vi.unstubAllGlobals());

describe("thalamAdapter", () => {
  it("sends the csrf header and yields the whole message so far on every event", async () => {
    const yields = await run(reply(wire(
      ["screen", { blocked: false, notice: "" }],
      ["facts", { title: "t", lines: ["a"], notes: [] }],
      ["summary", { text: "s" }], ["done", {}])));
    const texts = yields.map((y) => y.content.map((p) => p.text));
    expect(texts.at(-1)).toEqual(["Facts: t\n  a", "Model summary: s"]);
    expect(texts[1]).toEqual(["Facts: t\n  a"]); // the facts show before the summary exists
    const call = vi.mocked(fetch).mock.calls[0];
    expect((call[1]?.headers as Record<string, string>)["X-CSRF-Token"]).toBe("csrf-1");
    expect(call[1]?.credentials).toBe("same-origin");
  });

  it("a blocked turn yields one message holding the refusal", async () => {
    const yields = await run(reply(wire(
      ["screen", { blocked: true, notice: "", reply: "I only answer release questions." }],
      ["done", {}])));
    expect(yields.at(-1)?.content.map((p) => p.text)).toEqual(["I only answer release questions."]);
  });

  it("an error event yields the plain error text", async () => {
    const yields = await run(reply(wire(["error", { text: "Something went wrong." }], ["done", {}])));
    expect(yields.at(-1)?.content[0].text).toBe("Something went wrong.");
  });

  it("a 401 says the session ended and sends the browser to sign in", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { assign });
    const yields = await run(reply("", 401));
    expect(yields[0].content[0].text).toBe(SESSION_ENDED);
    expect(assign).toHaveBeenCalledWith("/login");
  });
});

describe("a stream that ends with nothing to show", () => {
  it("says so instead of leaving the page waiting", async () => {
    const yields = await run(reply(wire(["done", {}])));
    expect(yields.at(-1)?.content[0].text).toBe(NO_ANSWER);
  });
});

describe("formatFacts", () => {
  it("is a title line then indented lines and notes", () => {
    expect(formatFacts({ title: "t", lines: ["a", "b"], notes: [["n", "x"]] }))
      .toBe("Facts: t\n  a\n  b\n  n: x");
  });
});
