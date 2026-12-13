import { isFacts } from "./adapter";

/** One message, as plain text. Everything is a React child, so React escapes it: nothing here
 *  can become markup (SPEC-005-R12). The facts are monospaced; the model's summary is prose. */
export function Answer({ parts, role }: { parts: string[]; role: "user" | "assistant" }) {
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
