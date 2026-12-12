"""The adapter must write Pi's retry settings where Pi reads them: ~/.pi/agent/settings.json.

A first version wrote them to /tmp/harbor-pi-agent, which Pi ignores for built-in providers, and every retry
change was a silent no-op. This test runs the generated shell command in a throwaway HOME and checks the file.
Run from plugin/:  python3 -m unittest discover -s tests -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HARBOR_PY = Path.home() / ".local/share/uv/tools/harbor/bin/python"


@unittest.skipUnless(HARBOR_PY.exists(), "Harbor's Python is not installed here")
class AdapterSettingsTests(unittest.TestCase):
    def command(self):
        out = subprocess.run([str(HARBOR_PY), "-c",
                              "from harbor_adapter.copperline_pi import CopperlinePi as C; print(C.settings_command())"],
                             cwd=REPO, env={**os.environ, "PYTHONPATH": str(REPO)}, capture_output=True, text=True, check=True)
        return out.stdout

    def test_the_file_lands_in_pis_default_agent_dir_and_holds_the_retry_values(self):
        with tempfile.TemporaryDirectory() as home:
            subprocess.run(["bash", "-c", self.command()], env={"HOME": home, "PATH": os.environ["PATH"]}, check=True,
                           capture_output=True)
            written = json.loads((Path(home) / ".pi" / "agent" / "settings.json").read_text())
        self.assertEqual(written["retry"]["maxRetries"], 15)
        self.assertEqual(written["retry"]["provider"]["maxRetries"], 20)

    def test_it_does_not_use_harbors_private_config_dir(self):
        self.assertNotIn("harbor-pi-agent", self.command())


if __name__ == "__main__":
    unittest.main()
