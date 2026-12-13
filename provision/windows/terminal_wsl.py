"""Runs in Ubuntu via stdin. Never replace a customised .zshrc with a template."""
import base64
import hashlib
import json
import os
import shutil
import subprocess as sp
import sys
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def merge_zsh(text, template):
    if "typeset -g _shared_theme=" in text:
        return text
    marker = "source $ZSH/oh-my-zsh.sh"
    if text.splitlines().count(marker) != 1 or text.count(marker) != 1:
        return None
    prefix = template[template.index("typeset -g _shared_theme="):template.index(marker)]
    suffix = template[template.index("# Use validated colour values only."):]
    return text.replace(marker, prefix + marker) + "\n" + suffix


def merge_lua(text, edits):
    for old, new in edits:
        if new not in text:
            if text.count(old) != 1:
                raise ValueError("Unknown Neovim config near " + old.strip())
            text = text.replace(old, new, 1)
    return text


def save(backup, changes, shared=None, target=None):
    if not changes and shared is None:
        return
    if backup.exists():
        raise ValueError("Existing restore point. Preserving local edits: " + str(backup))
    backup.parent.mkdir(parents=True, exist_ok=True)
    before = {p: p.read_bytes() for p in changes}
    record = {str(p): [base64.b64encode(before[p]).decode(), digest(b)] for p,b in changes.items()}
    backup.write_text(json.dumps({"files":record, "linked":shared is not None}))
    written = []
    try:
        if shared is not None:
            shared.symlink_to(target)
        for p,b in changes.items():
            if p.read_bytes() != before[p]:
                raise RuntimeError("Concurrent edit: " + str(p))
            written.append(p)
            p.write_bytes(b)
    except BaseException:
        for p in written:
            p.write_bytes(before[p])
        if shared is not None and shared.is_symlink() and shared.readlink() == target:
            shared.unlink()
        backup.unlink()
        raise


def run(payload):
    home = Path.home()
    # wsl.exe -- python3 does not load the interactive Zsh PATH.
    os.environ["PATH"] = os.pathsep.join([str(home/".local/bin"), str(home/".local/share/mise/shims"),
                                         "/opt/nvim-linux-x86_64/bin", os.environ["PATH"]])
    src = Path(sp.check_output(["chezmoi","source-path"],text=True).strip()).resolve()
    shared = home / ".config/wezterm/terminal-sync"
    target = Path(sp.check_output(["wslpath","-u",payload["shared"]],text=True).strip())
    folder = home / ".cache/terminal-themes-v1"
    editor = folder / "editor-v2.json"
    shell = folder / "shell-v2.json"
    conf = src / "nvim-full/lua/config"
    allowed = {conf/"theme_sync.lua", conf/"background_mode.lua", src/"dot_zshrc.tmpl",home/".zshrc"}
    if payload["undo"]:
        for backup in (shell,editor):
            if not backup.exists():
                continue
            state = json.loads(backup.read_bytes())
            for name,(_,expected) in state["files"].items():
                p = Path(name)
                if p not in allowed or p.is_symlink() or digest(p.read_bytes()) != expected:
                    raise SystemExit("WSL edits preserved: " + name)
            for name,(data,_) in state["files"].items():
                Path(name).write_bytes(base64.b64decode(data))
            if state["linked"] and shared.is_symlink() and shared.readlink()==target:
                shared.unlink()
            backup.unlink()
        return
    if not (target/"editor.json").is_file():
        raise SystemExit("Missing Windows editor.json")
    if (shared.is_symlink() and shared.readlink()!=target) or (shared.exists() and not shared.is_symlink()):
        raise SystemExit("Keep existing WSL terminal-sync path")
    shared.parent.mkdir(parents=True,exist_ok=True)
    if not shutil.which("nvim"):
        raise SystemExit("nvim not visible in non-interactive WSL PATH")
    if (home/".config/nvim/lua/config/theme_sync.lua").resolve() != (conf/"theme_sync.lua").resolve():
        raise SystemExit("Unexpected active Neovim config: " + str((home/".config/nvim").resolve()))
    changes = {}
    for file, edits in payload["modules"].items():
        path = conf / file
        if path.is_symlink():
            raise SystemExit("Unexpected link: " + str(path))
        data = merge_lua(path.read_text(), edits).encode()
        if data != path.read_bytes():
            sp.run(["nvim","--headless","-u","NONE","-i","NONE","-n","-l","-"],
                   input=b"assert(loadstring(" + json.dumps(data.decode(),ensure_ascii=False).encode() + b"))",check=True)
            changes[path] = data
    save(editor, changes, None if shared.is_symlink() else shared, target)
    print("WSL Neovim config:",conf,flush=True)
    # Test the actual profile only when the plugin manager is already installed.
    verified = False
    if (home/".local/share/nvim/lazy/lazy.nvim").is_dir():
        cmd = 'lua vim.defer_fn(function() local ok,err=pcall(function() ' + payload["probe"] + ' end); if not ok then print(err); vim.cmd("cquit 1") else vim.cmd("qa!") end end,800)'
        try:
            sp.run(["nvim","--headless","-i","NONE","-n","-c",cmd],cwd=home,stdin=sp.DEVNULL,check=True,timeout=20)
            verified = True
        except (sp.CalledProcessError,sp.TimeoutExpired):
            print("WSL Neovim runtime check failed. Config retained for diagnosis.",flush=True)
    else:
        print("Neovim runtime check skipped: no local Lazy checkout")
    try:
        changes = {}
        for path in (src/"dot_zshrc.tmpl",home/".zshrc"):
            if path.is_symlink() or not path.is_file():
                raise ValueError("Zsh file is missing or linked")
            old = path.read_text()
            new = merge_zsh(old,payload["znew"])
            if new is None:
                raise ValueError("custom Zsh entry point")
            if new != old:
                if path.name == ".zshrc":
                    sp.run(["zsh","-n"],input=new.encode(),check=True)
                changes[path] = new.encode()
        sp.run(["chezmoi","diff","--",str(home/".zshrc")],stdout=sp.DEVNULL,check=True)
        save(shell,changes)
        print("WSL Zsh updated, local settings kept.")
    except (OSError,ValueError,sp.CalledProcessError) as exc:
        print("Zsh unchanged:",exc,"(independent of Neovim)")
    print("WSL Oh My Posh:",shutil.which("oh-my-posh") or "check in interactive Zsh")
    if not verified:
        raise SystemExit("Neovim files installed, runtime unverified.")


if __name__ == "__main__":
    run(json.load(sys.stdin))
