/**
 * Thin TypeScript shim for the Copperline router. Pi extensions must be TypeScript, so this is
 * the only TypeScript in the repo. It holds NO routing logic: it forwards raw facts to the
 * Python router (plugin/router/server.py) and returns the model Python chose.
 *
 * Pattern from Pi 1.9.1 examples/extensions/jev-router.ts (MIT-licensed Pi example): register a
 * virtual model whose route() runs before each LLM call. The routing logic, policy, engines,
 * estimator and traces are our own and live in Python.
 *
 * UNTESTED against a live Pi until the first container run; see KNOWN_GAPS.md.
 *
 * Environment:
 *   ROUTER_POLICY    path to policy/policy.yaml
 *   ROUTER_TRACE     path of the JSONL trace to write
 *   ROUTER_TASK_ID   task id recorded in every trace record
 *   ROUTER_CONFIG    configuration name recorded in the trace (for example "best")
 *   ROUTER_ENGINE    engine name, default "rules"
 *   ROUTER_PYTHON    python executable, default "python3"
 *
 * Commands:  /route  explains the latest decisions    /route off  pins the strong model and stops routing
 * Use:       pi -e ./plugin/shim/index.ts --model copperline/router
 */
import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { createInterface } from "node:readline";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PLUGIN_DIR = path.resolve(HERE, "..");
const EDIT_PATH_KEYS = ["path", "file_path", "filePath"];

type Tier = "strong" | "cheap";
interface TierModel { pi_provider: string; id: string }

/** One request, one reply, in order, over the Python process's stdin and stdout. */
class PythonRouter {
  private child: ChildProcessWithoutNullStreams;
  private waiting: Array<(reply: any) => void> = [];
  private chain: Promise<unknown> = Promise.resolve();

  constructor(python: string) {
    this.child = spawn(python, ["-m", "router.server"], { cwd: PLUGIN_DIR });
    createInterface({ input: this.child.stdout }).on("line", (line: string) => {
      const resolve = this.waiting.shift();
      if (resolve) resolve(JSON.parse(line));
    });
    this.child.on("exit", () => this.waiting.splice(0).forEach((r) => r({ error: "router process exited" })));
  }

  send(message: object): Promise<any> {
    const run = () => new Promise<any>((resolve) => {
      this.waiting.push(resolve);
      this.child.stdin.write(JSON.stringify(message) + "\n");
    });
    const next = this.chain.then(run, run);
    this.chain = next.catch(() => undefined);
    return next;
  }

  stop() { this.child.stdin.end(); }
}

function textOf(content: unknown): string {
  if (typeof content === "string") return content;
  if (!Array.isArray(content)) return "";
  return content.flatMap((b: any) => (b?.type === "text" ? [b.text] : [])).join("\n");
}

function pathOfArgs(args: any): string | null {
  for (const key of EDIT_PATH_KEYS) if (args && typeof args[key] === "string") return args[key];
  return null;
}

// Gemini 3 rejects (HTTP 400) a request whose history holds tool calls that carry no thought signature,
// which is the case for every tool call another provider's model made earlier in the same session.
// Google documents this placeholder for history that did not come from Gemini.
const GEMINI_PLACEHOLDER_SIGNATURE = "skip_thought_signature_validator";

/** Returns a copy of a Gemini request payload with a placeholder signature on unsigned tool calls,
 *  or undefined when there is nothing to change (not a Gemini payload, or every call is signed). */
export function signUnsignedToolCalls(payload: any): any | undefined {
  if (!payload || !Array.isArray(payload.contents)) return undefined;
  let changed = false;
  const contents = payload.contents.map((turn: any) => {
    if (!turn || turn.role !== "model" || !Array.isArray(turn.parts)) return turn;
    const parts = turn.parts.map((part: any) => {
      if (part && part.functionCall && !part.thoughtSignature) {
        changed = true;
        return { ...part, thoughtSignature: GEMINI_PLACEHOLDER_SIGNATURE };
      }
      return part;
    });
    return { ...turn, parts };
  });
  return changed ? { ...payload, contents } : undefined;
}

export default function (pi: ExtensionAPI) {
  const python = new PythonRouter(process.env.ROUTER_PYTHON ?? "python3");
  let models: Record<Tier, TierModel> | null = null;
  let ready: Promise<boolean> | null = null;
  let routingOff = false;
  let seen = 0;                       // messages already turned into facts
  let routedAt = 0;                   // when the current call was routed (for latency)

  // Settings come from environment variables, else from the JSON file the Harbor adapter writes.
  const configFile = process.env.ROUTER_CONFIG_FILE ?? "/tmp/copperline/config.json";
  const fileConfig: Record<string, string> = existsSync(configFile) ? JSON.parse(readFileSync(configFile, "utf8")) : {};

  function init(): Promise<boolean> {
    ready ??= python.send({
      op: "init",
      policy_path: process.env.ROUTER_POLICY ?? fileConfig.policy_path ?? path.resolve(PLUGIN_DIR, "..", "policy", "policy.yaml"),
      trace_path: process.env.ROUTER_TRACE ?? fileConfig.trace_path ?? path.resolve(process.cwd(), "traces", "trace.jsonl"),
      task_id: process.env.ROUTER_TASK_ID ?? fileConfig.task_id ?? "unknown-task",
      config: process.env.ROUTER_CONFIG ?? fileConfig.config ?? "best",
      engine: process.env.ROUTER_ENGINE ?? fileConfig.engine ?? "rules",
    }).then((r) => {
      if (r.error) { console.error("[router] init failed:", r.error); return false; }
      models = r.models;
      return true;
    });
    return ready;
  }

  /** Turn the messages since the last call into plain facts for Python. */
  function factsSince(messages: readonly any[]) {
    const argsById = new Map<string, any>();
    const recent: Array<{ tool: string; is_error: boolean; path: string | null }> = [];
    const paths: string[] = [];
    messages.forEach((m: any, i: number) => {
      if (m.role === "assistant" && Array.isArray(m.content)) {
        for (const b of m.content) if (b?.type === "toolCall") argsById.set(b.id, b.arguments ?? b.args);
      }
      if (i >= seen && m.role === "toolResult") {
        const p = pathOfArgs(argsById.get(m.toolCallId));
        recent.push({ tool: m.toolName, is_error: !!m.isError, path: p });
        if (p) paths.push(p);
      }
    });
    seen = messages.length;
    const lastUser = [...messages].reverse().find((m: any) => m.role === "user");
    return { recent, paths, prompt: lastUser ? textOf(lastUser.content).slice(0, 16_000) : null };
  }

  pi.registerVirtualModel({
    provider: "copperline",
    id: "router",
    name: "Copperline router",
    thinkingLevels: ["low", "medium", "high"],
    async route(request: any, ctx: any) {
      const stay = request.failed ?? request.previous;
      // Retries and requests outside the agent loop keep the model that was in use (no decision, no cache loss).
      if ((request.reason === "retry" || request.reason === "direct") && stay) {
        return { model: stay.model, thinkingLevel: stay.thinkingLevel ?? "medium" };
      }
      if (!(await init()) || routingOff || !models) {
        // Fail closed to one pinned model rather than guess.
        const m = models?.strong ?? { pi_provider: "google", id: "gemini-3.5-flash-lite" };
        return { model: ctx.modelRegistry.find(m.pi_provider, m.id), thinkingLevel: request.thinkingLevel };
      }
      const facts = factsSince(request.messages);
      routedAt = Date.now();
      const reply = await python.send({ op: "route", reason: request.reason, now: routedAt / 1000, ...facts });
      if (reply.error) {
        console.error("[router] route failed, pinning the strong model:", reply.error);
        const m = models.strong;
        return { model: ctx.modelRegistry.find(m.pi_provider, m.id), thinkingLevel: request.thinkingLevel };
      }
      return { model: ctx.modelRegistry.find(reply.pi_provider, reply.model), thinkingLevel: reply.effort };
    },
  });

  // The usage the provider reported, for every finished assistant message.
  // Keeps a switch from another provider back to Gemini from failing the request (see signUnsignedToolCalls).
  pi.on("before_provider_request", (event: any) => signUnsignedToolCalls(event.payload));

  pi.on("message_end", async (event: any) => {
    const m = event.message;
    if (m.role !== "assistant" || !m.usage || !models || routingOff) return;
    const tier: Tier = m.model === models.cheap.id ? "cheap" : "strong";
    await python.send({
      op: "usage", tier, now: Date.now() / 1000,
      uncached_input: m.usage.input ?? 0, cached_input: m.usage.cacheRead ?? 0,
      output: m.usage.output ?? 0, latency: routedAt ? (Date.now() - routedAt) / 1000 : 0,
    });
  });

  // A compaction empties the provider's cache: the next decision must price a cold cache.
  pi.on("session_compact", async () => { if (models && !routingOff) await python.send({ op: "compaction" }); });

  pi.on("session_shutdown", async () => {
    if (models && !routingOff) {
      // The test result is not known here; scripts/merge_outcomes.py adds it from Harbor's result file.
      const r = await python.send({ op: "finalize", outcome: { resolved: null, source: "pending harbor result" } });
      if (r.receipt) console.error(r.receipt);
    }
    python.stop();
  });

  // ---------------------------------------------------------------------------------------------
  // Second routing level: sub-tasks. The agent writes a SPEC; the Python router picks the model; a
  // child Pi process runs the spec in a fresh context (no history, nothing in any provider's cache).
  // ---------------------------------------------------------------------------------------------
  const SUBTASK_TIMEOUT_MS = 600_000;

  async function runChildPi(args: string[], cwd: string, signal?: AbortSignal) {
    const script = process.argv[1];
    const [command, argv] = script && existsSync(script) ? [process.execPath, [script, ...args]] : ["pi", args];
    return await new Promise<{ text: string; input: number; cached: number; output: number; code: number | null; error?: string }>((resolve) => {
      const child = spawn(command as string, argv as string[], { cwd, env: process.env, stdio: ["ignore", "pipe", "pipe"] });
      const out = { text: "", input: 0, cached: 0, output: 0 };
      let buffer = "", stderr = "", settled = false;
      const finish = (code: number | null, error?: string) => {
        if (settled) return;
        settled = true; clearTimeout(timer);
        resolve({ ...out, code, error: error ?? (code === 0 ? undefined : (stderr.trim().slice(-300) || `exit code ${code}`)) });
      };
      const timer = setTimeout(() => { child.kill("SIGTERM"); finish(null, "sub-task timed out"); }, SUBTASK_TIMEOUT_MS);
      signal?.addEventListener("abort", () => { child.kill("SIGTERM"); finish(null, "aborted"); });
      child.stdout.on("data", (chunk: Buffer) => {
        buffer += chunk.toString();
        const lines = buffer.split("\n"); buffer = lines.pop() ?? "";
        for (const line of lines) {
          let ev: any; try { ev = JSON.parse(line); } catch { continue; }
          const m = ev?.message;
          if (ev?.type !== "message_end" || m?.role !== "assistant") continue;
          out.input += m.usage?.input ?? 0; out.cached += m.usage?.cacheRead ?? 0; out.output += m.usage?.output ?? 0;
          const text = textOf(m.content); if (text) out.text = text;
        }
      });
      child.stderr.on("data", (chunk: Buffer) => { stderr += chunk.toString(); });
      child.on("error", (e: Error) => finish(null, `could not start the sub-task: ${e.message}`));
      child.on("close", (code: number | null) => finish(code));
    });
  }

  pi.registerTool({
    name: "delegate_subtask",
    label: "Delegate sub-task",
    description:
      "Hand one self-contained piece of work to a separate sub-task that starts with an EMPTY context. " +
      "It sees only the spec you write, so the spec must name every file, the exact change wanted and how to check it. " +
      "Use it for small, well-defined jobs (a test, a docstring, a mechanical edit), not for the whole task. " +
      "The router chooses the model. Returns the sub-task's final answer.",
    parameters: {
      type: "object",
      properties: {
        spec: { type: "string", description: "Complete written spec for the sub-task (under about 2000 tokens)." },
        paths: { type: "array", items: { type: "string" }, description: "Files the sub-task will touch, if known." },
      },
      required: ["spec"],
    },
    async execute(_id: string, params: any, signal: AbortSignal | undefined, _onUpdate: unknown, ctx: any) {
      const reply = (text: string) => ({ content: [{ type: "text" as const, text }], details: {} });
      if (routingOff || !(await init()) || !models) return reply("Sub-task routing is unavailable; do this work yourself.");
      const plan = await python.send({ op: "subtask_plan", spec: String(params.spec ?? ""), paths: params.paths ?? [] });
      if (plan.error) return reply(`Sub-task routing failed (${plan.error}); do this work yourself.`);
      if (!plan.allowed) return reply(`Sub-task refused (rule ${plan.rule}): ${plan.note}`);
      const started = Date.now();
      const child = await runChildPi(
        ["--mode", "json", "-p", "--no-session", "--provider", plan.pi_provider, "--model", plan.model,
         "--thinking", plan.effort, `Task (you start with no other context; finish it and reply with a short summary):\n${params.spec}`],
        ctx.cwd ?? process.cwd(), signal);
      await python.send({
        op: "subtask_usage", tier: plan.tier, uncached_input: child.input, cached_input: child.cached,
        output: child.output, latency: (Date.now() - started) / 1000,
      });
      const header = `[sub-task ran on ${plan.model}, rule ${plan.rule}]`;
      return reply(child.error ? `${header} FAILED: ${child.error}` : `${header}\n${child.text || "(no output)"}`);
    },
  });

  pi.registerCommand("route", {
    description: "Explain the latest routing decisions. '/route off' pins the strong model and stops routing.",
    handler: async (args: string, ctx: any) => {
      if ((args ?? "").trim() === "off") {
        routingOff = true;
        const m = models?.strong;
        if (m) await pi.setModel(ctx.modelRegistry.find(m.pi_provider, m.id));
        ctx.ui.notify(`Routing is off. Pinned to ${m?.id ?? "the strong model"}.`, "info");
        return;
      }
      if (!(await init()) || !models) { ctx.ui.notify("The router is not running.", "warning"); return; }
      const r = await python.send({ op: "explain", n: 3 });
      ctx.ui.notify(r.text ?? r.error, "info");
    },
  });
}
