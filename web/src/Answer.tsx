import { isFacts } from "./adapter";

/** One message, as plain text. Everything is a React child, so React escapes it: nothing here
 *  can become markup (SPEC-005-R12). The facts are monospaced; the model's summary is prose. */
export const WAITING = "Looking that up…";

export function Answer({ parts, role, running = false }:
  { parts: string[]; role: "user" | "assistant"; running?: boolean }) {
  // The local model takes tens of seconds to pick a lookup: say so instead of showing nothing.
  if (role === "assistant" && !parts.some((text) => text)) {
    return <div className="message assistant"><p className="waiting">{WAITING}</p></div>;
  }
  // A notice (for example "Redacted before answering") is not an answer: keep saying we are working.
  const working = role === "assistant" && running && !parts.some((text) => isFacts(text));
  return (
    <div className={`message ${role}`}>
      {parts.map((text, i) =>
        role === "assistant" && isFacts(text) ? (
          <pre key={i} className="facts">{text}</pre>
        ) : (
          <p key={i}>{text}</p>
        ),
      )}
      {working && <p className="waiting">{WAITING}</p>}
    </div>
  );
}
