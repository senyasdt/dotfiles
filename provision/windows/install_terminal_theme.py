"""Install the terminal adapters into the current chezmoi source, without global apply."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dot_config/wezterm"))
sys.dont_write_bytecode = True
import terminal_theme as theme

BASE = "bf3140e0772b8bb093b594811817070ba9a6ce0b"
TAB = "dot_config/wezterm/executable_tab_bar.lua"
MOTION = "dot_config/wezterm/goldfish.json"
FISH = "dot_config/wezterm/goldfish.txt"
WELCOME = "dot_config/wezterm/welcome.sh"
PROFILE = "dot_config/powershell/profile.ps1"
KEYS = "dot_config/wezterm/wezterm_vim.lua"
FILES = {
    KEYS: ".config/wezterm/wezterm_vim.lua",
    MOTION: ".config/wezterm/goldfish.json",
    FISH: ".config/wezterm/goldfish.txt",
    WELCOME: ".config/wezterm/welcome.sh",
    TAB: ".config/wezterm/tab_bar.lua",
    "dot_config/wezterm/executable_theme.lua.tmpl": ".config/wezterm/theme.lua",
    "dot_config/wezterm/executable_generate-theme-from-wallpaper.sh.tmpl": ".config/wezterm/generate-theme-from-wallpaper.sh",
    "dot_config/wezterm/terminal_theme.py": ".config/wezterm/terminal_theme.py",
    PROFILE: ".config/powershell/profile.ps1",
}
ZSH = "dot_zshrc.tmpl"
NVIM = "nvim-full/lua/config/theme_sync.lua"


def base(path):
    return sp.check_output(["git", "-C", ROOT, "show", BASE + ":" + path])


def normalized(b):
    return b.replace(b"\r\n", b"\n") if b is not None else None


def guard(path, before, target, old):
    if normalized(before) not in (None, normalized(old), normalized(target)):
        raise RuntimeError(f"Preserving local changes: {path}")


def fingerprint(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def install(home, source, fixture=False, check=False):
    folder = home / ".config/wezterm"
    config = ["chezmoi", "--no-pager", "--source", ROOT, "--destination", home]
    env = dict(os.environ, CHEZMOI_PROFILES="full,desktop")
    if not fixture:
        sp.run(["chezmoi", "--no-pager", "diff", "--", *[home / v for v in FILES.values()
                if (home / v).exists()]], check=True, stdout=sp.DEVNULL)
    backup = home / ".cache/terminal-themes-v1/windows.json"
    saved = theme.read(backup)
    previous = json.loads(saved) if saved else {}
    changes = {}
    for rel, out in FILES.items():
        src, dst = source / rel, home / out
        original, live = theme.read(src), theme.read(dst)
        new = (ROOT / rel).read_bytes()
        old = None if rel in (FISH, MOTION) or rel.endswith(".py") else base(rel)
        # Accept only known releases of the old welcome adapters.
        if fingerprint(normalized(original)) in {
            TAB: {"46e137e080604419d4830b6d08dc7093eb2ad44dd1db2a7f3d66216cc28b562b",
                  "7ece926af239b9060386d0eab985622580ff03024b64c5188e0f511759ee2b4c"},
            PROFILE: {"137e82ef942b8220494f68dbe7015aaf3baf4f60a453f2d56f7ffe38f57dc01f"},
        }.get(rel, ()):
            old = original
        # An exact match to the last installation can be upgraded in place.
        if rel in (TAB, PROFILE, WELCOME, FISH, MOTION, KEYS) and original is not None:
            if previous.get(str(src), [None, None])[1] == fingerprint(original):
                old = original
        guard(src, original, new, old)
        rendered = sp.check_output([*config, "cat", "--", dst], env=env)
        if not rendered.strip():
            raise ValueError(f"Not managed: {dst}")
        prior = None
        if old is not None and original is not None:
            prior = sp.check_output(["chezmoi", "--no-pager", "--source", source,
                                    "--destination", home, "cat", "--", dst], env=env)
        guard(dst, live, rendered, prior)
        changes[src] = (original, new)
        changes[dst] = (live, rendered)
    # Resolve before writing any source or live file.
    if not (home / theme.WT).is_file():
        raise RuntimeError("Windows Terminal settings not found")
    name, state = theme.plan(home)
    changes.update(state)
    wt = home / theme.WT
    original, planned = changes[wt]
    if saved:
        # Preserve settings changed since installation, including theme switches.
        upgrade = {path for rel in (TAB, PROFILE, WELCOME, FISH, MOTION, KEYS)
                   for path in (source / rel, home / FILES[rel])}
        changes = {p:v for p,v in changes.items() if p in upgrade}
        planned = original
    if not saved or previous.get(str(wt), [None, None])[1] == fingerprint(original):
        settings = json.loads(planned)
        profiles = settings["profiles"]
        if "intenseTextStyle" not in profiles.get("defaults", {}):
            for profile in profiles["list"]:
                if profile.get("name") == "PowerShell" and "intenseTextStyle" not in profile:
                    profile["intenseTextStyle"] = "all"
                    changes[wt] = (original, theme.encode(settings))
    changes = {k: v for k,v in changes.items() if v[0] != v[1]}
    if check:
        print(f"Windows preview: {name}, {len(changes)} files would change. Nothing written.")
        return
    if not changes:
        print("Already current:", name)
        return
    manifest = {str(path): [base64.b64encode(old).decode() if old is not None else None,
                            fingerprint(new)] for path, (old,new) in changes.items()}
    # Keep the original pre-install bytes across successive adapter upgrades.
    for key, record in manifest.items():
        if key in previous:
            record[0] = previous[key][0]
    theme.commit({backup: (saved, theme.encode({**previous, **manifest})), **changes})
    print("Windows installed:", name)


def undo(home, source):
    backup = home / ".cache/terminal-themes-v1/windows.json"
    if not backup.exists():
        return
    allowed = {source / p for p in FILES} | {home / p for p in FILES.values()} | {home / theme.WT}
    folder = home / ".config/wezterm"
    allowed.update(folder / p for p in ("active_scheme.toml","theme"))
    allowed.update(folder / "terminal-sync" / p for p in
                   ("roles.txt","roles.json","editor.json","fzf.txt","prompt.omp.json","previous"))
    changes = {}
    for key, (old, expected) in json.loads(backup.read_bytes()).items():
        path = Path(key)
        data = theme.read(path)
        if path not in allowed or fingerprint(data) != expected:
            raise RuntimeError(f"Refusing to overwrite changes: {path}. Switch to original theme first.")
        changes[path] = (data, base64.b64decode(old) if old is not None else None)
    theme.commit(changes)
    backup.unlink()
    print("Windows restored")


WSL = (Path(__file__).with_name("terminal_wsl.py")).read_text(encoding="utf8")
PROBE = """
local sync=require("config.theme_sync")
local selected=sync.current()
local state=vim.json.decode(table.concat(vim.fn.readfile(vim.fn.expand("~/.config/wezterm/terminal-sync/editor.json"))))
local function bg(name) return vim.api.nvim_get_hl(0,{name=name,link=false}).bg end
print("NVIM",vim.g.colors_name,selected.wezterm_theme,selected.palette.base,"WhichKey",bg("WhichKeyNormal"),"Picker",bg("SnacksPickerNormal"))
assert(selected.wezterm_theme==state.theme and selected.palette.base==state.palette.base,"palette mismatch")
assert(vim.g.colors_name and vim.g.colors_name:find("catppuccin"),"active colorscheme mismatch")
assert(bg("WhichKeyNormal") and not bg("Normal") and not bg("SnacksPickerNormal"),"panel mismatch")
print("WSL Neovim OK")
""".replace("\n"," ")


def wsl(home, reverse):
    new = (ROOT / NVIM).read_text(encoding="utf8")
    edits = []
    for old, start in [("function M.current()", "local shared ="),
                       ("  local path = active_scheme_path", "  if vim.env.WSL_DISTRO_NAME and vim.fn.filereadable(shared) == 1 then\n    --")]:
        i = new.index(start)
        j = new.index(old, i)
        if old.startswith("function"):
            j = new.index("  local state = M.read_active_scheme()", j)
            edits.append([old + "\n", new[i:j]])
        else:
            edits.append([old, new[i:j+len(old)]])
    edits.append(["\nreturn M\n", "\n"+new[new.index("-- Terminal Themes:"):]])
    mode = (ROOT / NVIM).with_name("background_mode.lua").read_text(encoding="utf8")
    mark = "function M.backdrop(overrides)\n"
    modules = {"theme_sync.lua":edits, "background_mode.lua":[
        [mark,mode[mode.index(mark):mode.index("  local defaults =", mode.index(mark))]]]}
    data = dict(undo=reverse, shared=str(home / ".config/wezterm/terminal-sync"), modules=modules,
                probe=PROBE, znew=(ROOT / ZSH).read_text(encoding="utf8"))
    # Send program and data as stdin, keeping shell quoting independent of paths.
    program = "import io,sys\nsys.stdin=io.StringIO(" + repr(json.dumps(data)) + ")\n" + WSL
    sp.run(["wsl.exe","-d","Ubuntu","--","python3","-"], input=program.encode(), check=True, timeout=90)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    action = cli.add_mutually_exclusive_group()
    action.add_argument("--undo",action="store_true")
    action.add_argument("--check",action="store_true")
    cli.add_argument("--windows-only",action="store_true")
    args = cli.parse_args()
    home = Path.home()
    src = Path(sp.check_output(["chezmoi","source-path"],text=True).strip())
    if args.check:
        install(home,src,check=True)
        sys.exit(0)
    if not args.windows_only and args.undo:
        wsl(home, True)
    (undo if args.undo else install)(home,src)
    if not args.windows_only and not args.undo:
        try:
            wsl(home,False)
        except (OSError,sp.SubprocessError):
            sys.exit("Windows installation succeeded. WSL was not verified.")
