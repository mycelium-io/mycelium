import { describe, expect, it } from "vitest";
import { agentLabel, agentTag } from "./agent-label";

describe("agentLabel", () => {
  it("names the agent CLI an agent runs, not how it takes part", () => {
    expect(agentLabel({ adapter: "claude_code", kind: null, framework: "codex" })).toBe("codex");
  });

  it("says agent when nothing recorded the CLI, as the name's tag does, never the adapter", () => {
    const unrecorded = { adapter: "claude_code", kind: null, framework: null };
    expect(agentLabel(unrecorded)).toBe("agent");
    expect(agentLabel(unrecorded)).toBe(agentTag(unrecorded));
    expect(agentLabel({ adapter: "a2a", kind: null, framework: null })).toBe("a2a");
  });

  it("names an engine by what it runs", () => {
    expect(agentLabel({ adapter: "engine", kind: "conductor", framework: null })).toBe("engine · conductor");
  });
});

describe("agentTag", () => {
  it("says the agent CLI beside the name, never the adapter", () => {
    expect(agentTag({ adapter: "claude_code", kind: null, framework: "codex" })).toBe("codex");
    expect(agentTag({ adapter: "claude_code", kind: null, framework: null })).toBe("agent");
  });

  it("says an engine's kind and a bridged service as a2a", () => {
    expect(agentTag({ adapter: "engine", kind: "conductor", framework: null })).toBe("conductor");
    expect(agentTag({ adapter: "a2a", kind: null, framework: null })).toBe("a2a");
  });
});
