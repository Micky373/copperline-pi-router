/**
 * Thin TypeScript shim (skeleton). Pi extensions must be TypeScript, so this is the only
 * TypeScript in the repo. It holds no routing logic: it forwards each routing request to
 * the Python router and returns the answer.
 *
 * Pattern from Pi 1.9.1 examples/extensions/jev-router.ts: register a virtual model whose
 * route() runs before each LLM call.
 *
 * Planned protocol (one JSON object per line over the Python process's stdin/stdout):
 *   request:  { "event": "route", "features": {...}, "prompt": "..." }
 *   response: { "tier": "cheap" | "strong", "effort": "low", "rule": "U1", ... }
 *
 * To be filled in after the Python router exists.
 */
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

export default function (_pi: ExtensionAPI) {
  // Intentionally empty until the Python router can answer route requests.
}
