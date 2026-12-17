import type { ChatModelAdapter } from "@assistant-ui/react";

export type Event = { kind: string; data: Record<string, unknown> };

export const SESSION_ENDED = "Your session has ended: sign in again.";
export const NO_ANSWER = "No answer came back. Try again.";
export const UNREACHABLE = "The service could not be reached. Try again in a moment.";

/** Server-Sent Events: blocks of `event:` and `data:` lines, separated by a blank line.
 *  Bytes are decoded as a stream, so a multi-byte character split across chunks stays whole. */
export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<Event> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  const parse = (block: string): Event | null => {
    let kind = "message";
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) kind = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
    }
    if (!data.length) return null;
    try {
      return { kind, data: JSON.parse(data.join("\n")) as Record<string, unknown> };
    } catch {
      return null;
    }
  };
  for (;;) {
    const { done, value } = await reader.read();
    pending += decoder.decode(value, { stream: !done });
    pending = pending.replace(/\r\n/g, "\n");
    let cut = pending.indexOf("\n\n");
    while (cut >= 0) {
      const event = parse(pending.slice(0, cut));
      pending = pending.slice(cut + 2);
      if (event) yield event;
      cut = pending.indexOf("\n\n");
    }
    if (done) {
      const last = parse(pending);
      if (last) yield last;
      return;
    }
  }
}

/** The facts as plain text: a title line, then each line indented. React escapes it. */
export function formatFacts(data: Record<string, unknown>): string {
  const lines = (data.lines as string[] | undefined) ?? [];
  const notes = (data.notes as [string, string][] | undefined) ?? [];
  const rows = [`Facts: ${String(data.title ?? "")}`, ...lines.map((line) => `  ${line}`)];
  for (const [label, text] of notes) rows.push(`  ${label}: ${text}`);
  return rows.join("\n");
}

export const isFacts = (text: string): boolean => text.startsWith("Facts: ");

type Say = { notice: string; facts: string; tail: string };

const parts = (say: Say) =>
  [say.notice, say.facts, say.tail]
    .filter((text) => text)
    .map((text) => ({ type: "text" as const, text }));

export function thalamAdapter(
  csrf: () => string,
  onWaiting: (proposal: number) => void = () => {},
): ChatModelAdapter {
  return {
    async *run({ messages, abortSignal }) {
      const last = [...messages].reverse().find((m) => m.role === "user");
      const question = last?.content.map((p) => (p.type === "text" ? p.text : "")).join("") ?? "";
      let response: Response;
      try {
        response = await fetch("/api/ask", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf() },
          credentials: "same-origin",
          body: JSON.stringify({ question }),
          signal: abortSignal,
        });
      } catch (error) {
        if (abortSignal?.aborted) throw error;
        yield { content: [{ type: "text", text: UNREACHABLE }] };
        return;
      }
      if (response.status === 401) {
        window.location.assign("/login");
        yield { content: [{ type: "text", text: SESSION_ENDED }] };
        return;
      }
      if (!response.ok || !response.body) {
        yield { content: [{ type: "text", text: UNREACHABLE }] };
        return;
      }
      const say: Say = { notice: "", facts: "", tail: "" };
      for await (const { kind, data } of readEvents(response.body)) {
        if (kind === "screen") say.notice = String(data.reply || data.notice || "");
        else if (kind === "facts") say.facts = formatFacts(data);
        else if (kind === "summary") say.tail = `Model summary: ${String(data.text ?? "")}`;
        else if (kind === "note" || kind === "error") say.tail = String(data.text ?? "");
        else if (kind === "waiting") {
          onWaiting(Number(data.proposal ?? 0)); // the chat is paused on this proposal
          continue;
        } else if (kind !== "done") continue;
        // Every yield replaces the whole message so far (assistant-ui's contract).
        yield { content: parts(say) };
      }
      if (!parts(say).length) yield { content: [{ type: "text", text: NO_ANSWER }] };
    },
  };
}
