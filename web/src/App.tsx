import {
  AssistantRuntimeProvider,
  ComposerPrimitive,
  ThreadPrimitive,
  useAuiState,
  useLocalRuntime,
} from "@assistant-ui/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Answer } from "./Answer";
import { Waiting } from "./Waiting";
import { thalamAdapter } from "./adapter";

type Me = { user: string; name: string; csrf: string };

const EXAMPLES = [
  "What does cart-api depend on?",
  "What is going out this week?",
  "Is it safe to release payments-api before ledger-svc?",
];

function Message() {
  const message = useAuiState((s) => s.message);
  const parts = message.content.map((p) => (p.type === "text" ? p.text : ""));
  const running = message.role === "assistant" && message.status?.type === "running";
  return <Answer parts={parts} running={running}
                 role={message.role === "user" ? "user" : "assistant"} />;
}

function Chat({ me }: { me: Me }) {
  const csrf = useRef(me.csrf);
  const [waiting, setWaiting] = useState<number | null>(null);
  const runtime = useLocalRuntime(
    useMemo(() => thalamAdapter(() => csrf.current, setWaiting), []),
  );
  const signOut = async () => {
    await fetch("/logout", {
      method: "POST",
      headers: { "X-CSRF-Token": me.csrf },
      credentials: "same-origin",
    });
    window.location.assign("/login");
  };
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <header>
        <strong>Thalam</strong>
        <span>{me.name || me.user}</span>
        <button type="button" onClick={signOut}>Sign out</button>
      </header>
      <ThreadPrimitive.Root className="thread">
        <ThreadPrimitive.Viewport className="viewport">
          <ThreadPrimitive.Empty>
            <div className="empty">
              <p>Ask about releases. For example:</p>
              <ul>{EXAMPLES.map((q) => <li key={q}>{q}</li>)}</ul>
            </div>
          </ThreadPrimitive.Empty>
          <ThreadPrimitive.Messages>{() => <Message />}</ThreadPrimitive.Messages>
        </ThreadPrimitive.Viewport>
        {waiting ? <Waiting proposal={waiting} /> : null}
        <ComposerPrimitive.Root className="composer">
          <ComposerPrimitive.Input placeholder="Ask a release question" rows={1} autoFocus />
          <ComposerPrimitive.Send>Send</ComposerPrimitive.Send>
        </ComposerPrimitive.Root>
      </ThreadPrimitive.Root>
    </AssistantRuntimeProvider>
  );
}

export function App() {
  const [me, setMe] = useState<Me | null>(null);
  useEffect(() => {
    fetch("/api/me", { credentials: "same-origin" }).then(async (reply) => {
      if (reply.status === 401) window.location.assign("/login");
      else if (reply.ok) setMe((await reply.json()) as Me);
    });
  }, []);
  return me ? <Chat me={me} /> : <p className="loading">Signing in…</p>;
}
