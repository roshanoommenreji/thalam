import { useEffect, useState } from "react";

/** Shown while the chat is paused on a proposal (SPEC-008-R9). It polls one read-only route until
 *  the executor has recorded an outcome, then shows the fixed sentence the server wrote. The text
 *  is rendered as text only: React escapes it. */
export function Waiting({ proposal, thread = "web", intervalMs = 5000 }: {
  proposal: number;
  thread?: string;
  intervalMs?: number;
}) {
  const [notice, setNotice] = useState("");
  useEffect(() => {
    setNotice("");
    let live = true;
    const id = setInterval(async () => {
      try {
        const reply = await fetch(`/api/thread/${thread}/notice`, { credentials: "same-origin" });
        if (reply.status === 401) window.location.assign("/login");
        if (!reply.ok) return;
        const { text } = (await reply.json()) as { text?: string };
        if (live && text) {
          setNotice(text);
          clearInterval(id);
        }
      } catch {
        /* keep waiting: the next tick tries again */
      }
    }, intervalMs);
    return () => {
      live = false;
      clearInterval(id);
    };
  }, [proposal, thread, intervalMs]);
  return <p className="banner" role="status">{notice || `Waiting for approval of proposal ${proposal}`}</p>;
}
