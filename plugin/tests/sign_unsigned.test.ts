// Run with:  node --test tests/sign_unsigned.test.ts   (Node 22.18+ runs TypeScript directly)
import { test } from "node:test";
import assert from "node:assert/strict";
import { signUnsignedToolCalls } from "../shim/index.ts";

const call = (name: string, sig?: string) => ({ functionCall: { name, args: {} }, ...(sig ? { thoughtSignature: sig } : {}) });

test("adds the placeholder to an unsigned tool call and keeps a real signature", () => {
  const payload = { model: "gemini-3.5-flash-lite", contents: [
    { role: "user", parts: [{ text: "go" }] },
    { role: "model", parts: [call("bash"), call("read", "REAL")] },
  ] };
  const out = signUnsignedToolCalls(payload);
  assert.equal(out.contents[1].parts[0].thoughtSignature, "skip_thought_signature_validator");
  assert.equal(out.contents[1].parts[1].thoughtSignature, "REAL");
  assert.equal(payload.contents[1].parts[0].thoughtSignature, undefined, "the input is not mutated");
  assert.equal(out.model, "gemini-3.5-flash-lite");
});

test("returns undefined when nothing needs changing", () => {
  assert.equal(signUnsignedToolCalls({ contents: [{ role: "model", parts: [call("bash", "REAL")] }] }), undefined);
  assert.equal(signUnsignedToolCalls({ messages: [] }), undefined);       // not a Gemini payload
  assert.equal(signUnsignedToolCalls(undefined), undefined);
});

test("does not touch user turns or plain text parts", () => {
  const out = signUnsignedToolCalls({ contents: [
    { role: "user", parts: [{ functionResponse: { name: "bash", response: {} } }] },
    { role: "model", parts: [{ text: "hi" }, call("bash")] },
  ] });
  assert.equal(out.contents[0].parts[0].thoughtSignature, undefined);
  assert.equal(out.contents[1].parts[0].thoughtSignature, undefined);
  assert.equal(out.contents[1].parts[1].thoughtSignature, "skip_thought_signature_validator");
});
