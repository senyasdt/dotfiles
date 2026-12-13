"""Run with python -B provision/tests/test_terminal_theme.py on Windows."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "provision/windows"))
import install_terminal_theme as setup
from install_terminal_theme import theme


class TestTheme(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home with spaces"
        self.src = Path(tmp.name) / "src"
        self.folder = self.home / ".config/wezterm"
        self.state = self.folder / "terminal-sync"
        for rel in (".chezmoiignore.tmpl", ".chezmoiignore", ".chezmoidata/windows-desktop.json",
                    *[n for n in setup.FILES if n not in (setup.FISH, setup.MOTION) and not n.endswith(".py")]):
            file = self.src / rel
            file.parent.mkdir(exist_ok=True, parents=True)
            file.write_bytes(setup.base(rel))
        shutil.copytree(root / "dot_config/wezterm/themes", self.folder / "themes")
        (self.folder / "opacity").write_text("0.60")
        (self.folder / "active_scheme.toml").write_text('theme = "nord-cold-grey"\n')
        (self.folder.parent / "powershell").mkdir()
        shutil.copyfile(root / "dot_config/powershell/druzh.omp.json",
                        self.folder.parent / "powershell/druzh.omp.json")
        self.wt = self.home / theme.WT
        self.wt.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(root / theme.WT, self.wt)
        self.old = self.wt.read_bytes()

    def switch(self, name=None, generate=False):
        return theme.commit(theme.plan(self.home, name, generate)[1])

    def test_install_restore(self):
        setup.install(self.home, self.src, True)
        self.assertTrue((self.folder / "theme.lua").exists())
        setup.install(self.home, self.src, True)
        setup.undo(self.home, self.src)
        self.assertEqual(self.wt.read_bytes(), self.old)
        self.assertFalse((self.folder / "terminal_theme.py").exists())

    def test_upgrade_existing_welcome(self):
        tab = self.src / setup.TAB
        live = self.home / setup.FILES[setup.TAB]
        old_source = tab.read_bytes()
        version = subprocess.check_output(["git", "-C", root, "show", "8e81c7d:" + setup.TAB])
        tab.write_bytes(version)
        live.write_bytes(version)
        backup = self.home / ".cache/terminal-themes-v1/windows.json"
        backup.parent.mkdir(parents=True)
        backup.write_bytes(theme.encode({
            str(path): [setup.base64.b64encode(old_source).decode(), setup.fingerprint(version)]
            for path in (tab, live)
        }))
        setup.install(self.home, self.src, True)
        self.assertNotIn(b"1337;File", live.read_bytes())
        self.assertIn(b"animate_fish", live.read_bytes())
        self.assertEqual((self.folder/"goldfish.json").read_bytes(), (root/setup.MOTION).read_bytes())
        self.assertIn(b"goldfish.txt", (self.folder/"welcome.sh").read_bytes())
        self.assertTrue((self.folder/"goldfish.txt").exists())
        self.assertEqual(self.wt.read_bytes(), self.old)
        setup.undo(self.home, self.src)
        self.assertEqual(tab.read_bytes(), old_source)
        self.assertEqual(live.read_bytes(), old_source)

    def test_switch(self):
        self.switch()
        self.assertEqual(self.switch(), 0)
        settings = json.loads(self.wt.read_bytes())
        self.assertEqual(settings["schemes"][-1]["background"], "#24272d")
        self.assertEqual(settings["actions"], json.loads(self.old)["actions"])
        for p in settings["profiles"]["list"]:
            if p["name"] in ("PowerShell", "Ubuntu"):
                self.assertEqual(p["opacity"], 60)
                self.assertEqual(p["colorScheme"], "Dotfiles Sync")
        self.switch("forest")
        self.assertEqual(json.loads(self.wt.read_bytes())["schemes"][-1]["background"], "#0b1114")
        self.switch("--previous")
        self.assertEqual(json.loads(self.wt.read_bytes()), settings)
        self.assertEqual(json.loads((self.state / "roles.json").read_bytes())["Command"], "#8ca9cc")
        subprocess.run(["fzf","--filter=abc"],env={**os.environ, "FZF_DEFAULT_OPTS":
                       (self.state / "fzf.txt").read_text().strip()}, input=b"abc\n",check=True,stdout=-1)

    def test_two_generations(self):
        def fixture(name):
            return (self.folder / f"themes/{name}.toml").read_bytes(), theme.encode({"base":"#222222"})
        with patch.object(theme,"generate",side_effect=[fixture("forest"),fixture("cold-grey")]):
            self.switch(generate=True)
            self.switch(generate=True)
        self.switch("--previous")
        self.assertEqual(json.loads(self.wt.read_bytes())["schemes"][-1]["background"], "#0b1114")

    def test_rollback(self):
        original = theme.replace
        def fail(path,data):
            if path.name=="roles.json":
                raise OSError("simulated failure")
            original(path,data)
        with patch.object(theme,"replace",side_effect=fail), self.assertRaises(OSError):
            self.switch("cold-grey")
        self.assertEqual(self.wt.read_bytes(),self.old)
        self.assertFalse((self.state/"prompt.omp.json").exists())

    def test_conflict(self):
        _, changes=theme.plan(self.home,"cold-grey")
        self.wt.write_bytes(b"changed")
        with self.assertRaises(RuntimeError):
            theme.commit(changes)
        self.assertEqual(self.wt.read_bytes(),b"changed")

    def test_failure(self):
        with patch.object(theme,"generate",side_effect=ValueError("bad wallpaper")), self.assertRaises(ValueError):
            self.switch(generate=True)
        with self.assertRaises(ValueError):
            self.switch("../outside")
        self.assertEqual(self.wt.read_bytes(), self.old)

    def test_wsl_payload(self):
        with patch.object(setup.sp,"run") as run:
            run.return_value.stdout=setup.ROOT.joinpath("dot_zshrc.tmpl").read_bytes()
            setup.wsl(self.home,False)
            compile(run.call_args.kwargs["input"],"WSL","exec")


if __name__ == "__main__":
    unittest.main()
