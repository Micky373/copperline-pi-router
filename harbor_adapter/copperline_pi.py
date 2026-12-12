"""Harbor agent adapter: Harbor's built-in Pi agent plus the Copperline router plugin.

CREDIT: this class subclasses `harbor.agents.installed.pi.Pi` from Harbor 0.28.0 and
reuses all of its install and run logic unchanged. The parts that are ours are only the
three overrides below (marked OURS): upload the plugin into the task container, write its
settings, and add one `--extension` flag to the Pi command.

Run a task with the plugin (from the repo root so Harbor can import this module):

    PYTHONPATH=. harbor run -a harbor_adapter.copperline_pi:CopperlinePi \
        -m copperline/router --skip-credential-checks --ak version=1.9.1 --ak router_config=best \
        --ae GEMINI_API_KEY=... --ae NVIDIA_API_KEY=... \
        -t swe-rebench/<task id> -n 1

The trace is written inside the container to /logs/agent/trace.jsonl, which Harbor copies to
jobs/<job>/<trial>/agent/trace.jsonl.
"""
import asyncio
import json
import shlex
from pathlib import Path, PurePosixPath

from pydantic import Field

from harbor.agents.installed.pi import Pi, PiOptions

REPO = Path(__file__).resolve().parents[1]
REMOTE = PurePosixPath("/tmp/copperline")
SHIM_REMOTE = REMOTE / "plugin" / "shim" / "index.ts"
CONFIG_REMOTE = REMOTE / "config.json"


class CopperlineOptions(PiOptions):
    """Harbor rejects unknown --ak keys, so our two settings are declared here (OURS)."""
    router_config: str = Field(default="best", description="Config name written into every trace record.")
    router_engine: str = Field(default="rules", description="Decision engine: rules.")
    router_enabled: bool = Field(default=True, description="False: pinned model, no plugin (configs A and B).")


# Pi retries in two layers. The AGENT layer (default 3 retries) skips any error whose text matches "quota exceeded",
# and Gemini's free-tier per-minute limits (15 requests and 250,000 input tokens a minute) say exactly that, so they
# ended sessions at call 10 to 24 (evidence/smoke, evidence/a_adapter_smoke, runs/RUNLOG.md). It does retry
# "high demand" 503s, so it gets 15 attempts. The PROVIDER layer (default 0 retries) retries any HTTP 429 or 5xx by status
# code, honours the server's wait, and otherwise waits up to 8 s each time; 20 of those outlast the one-minute window.
# All three configurations get these same settings, so rate limiting does not decide the comparison.
PI_RETRY_SETTINGS = {"retry": {"enabled": True, "maxRetries": 15, "baseDelayMs": 2000, "maxAgentDelayMs": 60000,
                               "provider": {"maxRetries": 20, "maxRetryDelayMs": 60000}}}


class CopperlinePi(Pi):
    options_model = CopperlineOptions

    # ---- OURS: put the plugin in the container and write its settings ----

    INSTALL_ATTEMPTS = 4

    @staticmethod
    def settings_command() -> str:
        """Shell command that writes the retry settings to Pi's default agent directory (same for A, B and Best)."""
        body = json.dumps(PI_RETRY_SETTINGS, indent=2)
        return ('mkdir -p "$HOME/.pi/agent" && cat > "$HOME/.pi/agent/settings.json" <<\'COPPERLINE_EOF\'\n'
                + body + '\nCOPPERLINE_EOF\n'
                'cat "$HOME/.pi/agent/settings.json"')

    async def _install_with_retries(self, environment) -> None:
        """Harbor's own Node + Pi install, unchanged, tried again when the network resets the download.

        Harbor does not retry an install failure (its default retry policy skips agent errors), and on this
        connection `git clone` of nvm inside the container is reset about one run in three. Only the install
        is retried here; a failure while the agent works is never retried.
        """
        for attempt in range(1, self.INSTALL_ATTEMPTS + 1):
            try:
                await super().install(environment)
                return
            except Exception as exc:
                self.logger.warning("install attempt %d/%d failed: %s", attempt, self.INSTALL_ATTEMPTS, str(exc)[:200])
                if attempt == self.INSTALL_ATTEMPTS:
                    raise
                await self.exec_as_agent(environment, command='rm -rf "$HOME/.nvm"')   # a partial clone breaks the next try
                await asyncio.sleep(5 * attempt)

    async def install(self, environment) -> None:
        await self._install_with_retries(environment)
        # Pi reads settings from its agent directory. Harbor points PI_CODING_AGENT_DIR at its own folder only for
        # custom-endpoint or MCP runs, so for the built-in google and nvidia providers the directory is Pi's default,
        # ~/.pi/agent. (A first version wrote to Harbor's folder and was silently ignored: Pi's retry events showed
        # "maxAttempts": 3, its default. See runs/RUNLOG.md.)
        await self.exec_as_agent(environment, command=self.settings_command())
        if not self.options.router_enabled:      # configs A and B: pinned model, no plugin
            return
        await self.exec_as_agent(environment, command=f"mkdir -p {REMOTE}/plugin")
        for local, remote in (("plugin/router", REMOTE / "plugin" / "router"),
                              ("plugin/shim", REMOTE / "plugin" / "shim"),
                              ("policy", REMOTE / "policy")):
            await environment.upload_dir(REPO / local, remote.as_posix())
        # The router is Python and reads a YAML policy: make sure both are there. Fail loudly if not.
        await self.exec_as_agent(
            environment,
            command=("set -eu; python3 --version; "
                     "python3 -c 'import yaml' 2>/dev/null || python3 -m pip install --quiet pyyaml; "
                     "python3 -c 'import yaml; print(\"pyyaml\", yaml.__version__)'"),
        )
        settings = {
            "policy_path": (REMOTE / "policy" / "policy.yaml").as_posix(),
            "trace_path": (PurePosixPath(str(self.environment_logs_dir)) / "trace.jsonl").as_posix(),
            "task_id": Path(str(self.logs_dir)).parent.name,     # the trial folder name
            "config": self.options.router_config,
            "engine": self.options.router_engine,
        }
        await self._upload_config_text(
            environment, content=json.dumps(settings, indent=2) + "\n",
            remote_path=CONFIG_REMOTE.as_posix(), filename="config.json")

    # ---- OURS: tell Pi to load the plugin ----

    def build_cli_flags(self) -> str:
        base = super().build_cli_flags()
        if not self.options.router_enabled:
            return base
        return (base + " " if base else "") + "--extension " + shlex.quote(SHIM_REMOTE.as_posix())
