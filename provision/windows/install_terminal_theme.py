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
FILES = {
    "dot_config/wezterm/executable_theme.lua.tmpl": ".config/wezterm/theme.lua",
    "dot_config/wezterm/executable_generate-theme-from-wallpaper.sh.tmpl": ".config/wezterm/generate-theme-from-wallpaper.sh",
    "dot_config/wezterm/terminal_theme.py": ".config/wezterm/terminal_theme.py",
    "dot_config/powershell/profile.ps1": ".config/powershell/profile.ps1",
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
    changes = {}
    for rel, out in FILES.items():
        src, dst = source / rel, home / out
        original, live = theme.read(src), theme.read(dst)
        new = (ROOT / rel).read_bytes()
        old = None if rel.endswith(".py") else base(rel)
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
    changes = {k: v for k,v in changes.items() if v[0] != v[1]}
    if check:
        print(f"Windows preview: {name}, {len(changes)} files would change. Nothing written.")
        return
    if not changes:
        print("Already current:", name)
        return
    backup = home / ".cache/terminal-themes-v1/windows.json"
    if backup.exists():
        raise RuntimeError(f"Existing installation differs. Review {backup} before upgrading.")
    manifest = {str(path): [base64.b64encode(old).decode() if old is not None else None,
                            fingerprint(new)] for path, (old,new) in changes.items()}
    theme.commit({backup: (None, theme.encode(manifest)), **changes})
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


WSL = r'''
from pathlib import Path
import hashlib, subprocess as sp, json, sys, base64
home = Path.home()
src = Path(sp.check_output(["chezmoi","source-path"],text=True).strip())
wt = home / ".config/wezterm"
shared = wt / "terminal-sync"
backup = home / ".cache/terminal-themes-v1/wsl.json"
payload = json.load(sys.stdin)
target = Path(sp.check_output(["wslpath","-u",payload["shared"]],text=True).strip())
paths = [src / "dot_zshrc.tmpl",home / ".zshrc",src / "nvim-full/lua/config/theme_sync.lua"]
def digest(b):return hashlib.sha256(b).hexdigest()
if payload["undo"]:
    if not backup.exists():sys.exit(0)
    state=json.loads(backup.read_bytes())
    if [digest(p.read_bytes()) for p in paths] != state["after"]:
        raise SystemExit("WSL files changed. Keep local edits.")
    for p,data in zip(paths,state["before"]):p.write_bytes(base64.b64decode(data))
    if state["linked"] and shared.is_symlink() and shared.readlink()==target:shared.unlink()
    backup.unlink()
    sys.exit(0)
if not (target/"roles.txt").is_file():raise SystemExit("Missing Windows palette")
if shared.is_symlink() and shared.readlink()!=target or shared.exists() and not shared.is_symlink():
    raise SystemExit("Keep existing WSL terminal-sync path")
if backup.exists():
    if [digest(p.read_bytes()) for p in paths] == json.loads(backup.read_bytes())["after"]:
        print("WSL already current")
        sys.exit(0)
    raise SystemExit("WSL has local changes")
if paths[1].is_symlink():raise SystemExit("WSL .zshrc is a symlink, check first")
before=[p.read_bytes() for p in paths]
for b in before[:2]:
    if b.decode().strip() not in (payload["zold"].strip(),payload["znew"].strip()):
        raise SystemExit("Local .zshrc edits preserved")
lua=before[2].decode()
for old,new in payload["edits"]:
    if new not in lua:
        if lua.count(old)!=1:raise SystemExit("Unrecognized theme_sync.lua")
        lua=lua.replace(old,new,1)
after=[payload["znew"].encode()]*2+[lua.encode()]
sp.run(["zsh","-n"],input=after[1],check=True)
sp.run(["chezmoi","diff","--",str(paths[1])],stdout=sp.DEVNULL,check=True)
wt.mkdir(parents=True,exist_ok=True)
backup.parent.mkdir(parents=True,exist_ok=True)
linked=not shared.is_symlink()
backup.write_text(json.dumps(dict(before=[base64.b64encode(b).decode() for b in before],
                                 after=[digest(b) for b in after],linked=linked)))
try:
    if linked:shared.symlink_to(target)
    for p,b in zip(paths,after):p.write_bytes(b)
    sp.run(["chezmoi","verify","--",str(paths[1])],check=True)
except BaseException:
    for p,b in zip(paths,before):p.write_bytes(b)
    if linked and shared.is_symlink() and shared.readlink()==target:shared.unlink()
    backup.unlink()
    raise
print("WSL installed. If oh-my-posh is missing, Spaceship remains active.")
'''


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
    data = dict(undo=reverse, shared=str(home / ".config/wezterm/terminal-sync"), edits=edits,
                zold=base(ZSH).decode(), znew=(ROOT / ZSH).read_text(encoding="utf8"))
    # Send program and data as stdin, keeping shell quoting independent of paths.
    program = "import io,sys\nsys.stdin=io.StringIO(" + repr(json.dumps(data)) + ")\n" + WSL
    sp.run(["wsl.exe","-d","Ubuntu","--","python3","-"], input=program.encode(), check=True, timeout=60)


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
