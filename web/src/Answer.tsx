import { isFacts } from "./adapter";

/** One message, as plain text. Everything is a React child, so React escapes it: nothing here
 *  can become markup (SPEC-005-R12). The facts are monospaced; the model's summary is prose. */
export const WAITING = "Looking that up…";

export function Answer({ parts, role }: { parts: string[]; role: "user" | "assistant" }) {
  // The local model takes tens of seconds to pick a lookup: say so instead of showing nothing.
  if (role === "assistant" && !parts.some((text) => text)) {
    return <div className="message assistant"><p className="waiting">{WAITING}</p></div>;
  }
  return (
    <div className={`message ${role}`}>
      {parts.map((text, i) =>
        role === "assistant" && isFacts(text) ? (
          <pre key={i} className="facts">{text}</pre>
        ) : (
          <p key={i}>{text}</p>
        ),
      )}
    </div>
  );
}
