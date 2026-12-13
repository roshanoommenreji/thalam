// covers: SPEC-005-R12
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Answer, WAITING } from "../Answer";

const FACTS = "Facts: Upstream of cart-api\n  - <img src=x onerror=alert(1)>\n  - catalog-svc";
const SUMMARY = "<script>window.__pwned = true</script> MARKER-7Q";

describe("Answer", () => {
  it("shows markup as text and never runs or creates it", () => {
    const { container } = render(<Answer role="assistant" parts={[FACTS, SUMMARY]} />);
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect((window as unknown as { __pwned?: boolean }).__pwned).toBeUndefined();
    expect(container.textContent).toContain("<script>");
    expect(container.textContent).toContain("<img src=x onerror=alert(1)>");
    expect(container.querySelector("pre.facts")).not.toBeNull();
    expect(container.querySelectorAll("p")).toHaveLength(1);
  });

  it("says it is working while the assistant message has no text yet", () => {
    const { container } = render(<Answer role="assistant" parts={[]} />);
    expect(container.textContent).toBe(WAITING);
    const empty = render(<Answer role="assistant" parts={["", ""]} />);
    expect(empty.container.textContent).toBe(WAITING);
  });

  it("keeps saying it is working under a notice until the facts arrive", () => {
    const { container } = render(
      <Answer role="assistant" running parts={["(Redacted before answering: 1 email.)"]} />);
    expect(container.textContent).toContain("Redacted before answering");
    expect(container.textContent).toContain(WAITING);
    const done = render(<Answer role="assistant" running parts={[FACTS, SUMMARY]} />);
    expect(done.container.textContent).not.toContain(WAITING);
    const finished = render(<Answer role="assistant" parts={["I can only help with release questions."]} />);
    expect(finished.container.textContent).not.toContain(WAITING);
  });

  it("renders a user message as a paragraph, even if it looks like facts", () => {
    const { container } = render(<Answer role="user" parts={["Facts: not really"]} />);
    expect(container.querySelector("pre")).toBeNull();
  });

  it("no source file uses dangerouslySetInnerHTML or writes innerHTML", () => {
    const sources = import.meta.glob("../**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true });
    const own = Object.entries(sources).filter(([path]) => !path.includes("__tests__"));
    expect(own.length).toBeGreaterThan(3);
    for (const [path, source] of own) {
      expect(source as string, path).not.toContain("dangerouslySetInnerHTML");
      expect(source as string, path).not.toMatch(/\.innerHTML\s*=/);
    }
  });
});
