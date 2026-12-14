"""Windows side of the WezTerm theme picker. Python 3.11+, no dependencies."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tomllib
from contextlib import contextmanager

WT = Path("AppData/Local/Packages/Microsoft.WindowsTerminal_8wekyb3d8bbwe/LocalState/settings.json")
ANSI = "black red green yellow blue purple cyan white".split()
DEFAULT = "nord-cold-grey"


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def read(path):
    return path.read_bytes() if path.exists() else None


def replace(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        out.write(data)
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def commit(changes):
    applied = []
    try:
        for path, (before, after) in changes.items():
            if read(path) != before:
                raise RuntimeError(f"Concurrent edit: {path.name}")
            if before != after:
                replace(path, after)
                applied.append(path)
    except BaseException:
        for path in reversed(applied):
            before, after = changes[path]
            if read(path) == after:
                replace(path, before)
        raise
    return len(applied)


@contextmanager
def locked(folder):
    import msvcrt
    with (folder / "sync.lock").open("a+b") as f:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def scheme(raw):
    c = tomllib.loads(raw.decode("utf-8-sig"))["colors"]
    result = {"foreground": c["foreground"], "background": c["background"],
              "cursorColor": c["cursor_bg"], "selectionBackground": c["selection_bg"]}
    for group, prefix in (("ansi", ""), ("brights", "bright")):
        for name, value in zip(ANSI, c[group], strict=True):
            result[prefix + name.title() if prefix else name] = value
    for value in result.values():
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError("Invalid RGB value")
    return result


def terminal(raw, colors, opacity):
    # Only the dedicated adapter is replaced. Leave hand-edited schemes intact.
    wt = json.loads(raw.decode("utf-8-sig"))
    name = "Dotfiles Sync"
    schemes = wt.setdefault("schemes", [])
    schemes[:] = [s for s in schemes if s.get("name") != name]
    schemes.append({"name": name, **colors})
    profiles = wt["profiles"]
    defaults = profiles.setdefault("defaults", {})
    defaults["colorScheme"] = name
    for p in profiles["list"]:
        if (p.get("name") in ("PowerShell", "Windows PowerShell", "Ubuntu")
                or p.get("source") in ("Microsoft.WSL", "Windows.Terminal.Wsl",
                                       "Windows.Terminal.PowershellCore")):
            p.update(colorScheme=name, opacity=round(100 * opacity), useAcrylic=True)
    return encode(wt)


def adapters(colors, prompt):
    c = colors
    roles = dict(Command=c["blue"], Parameter=c["purple"], String=c["green"],
                 Variable=c["yellow"], Number=c["brightPurple"], Type=c["cyan"],
                 Operator=c["brightYellow"], Error=c["brightRed"], Comment=c["brightBlack"],
                 InlinePrediction=c["brightBlack"], Selection=c["selectionBackground"],
                 Default=c["foreground"])
    # Input is the existing Oh My Posh template, including Git and transient prompt.
    replacements = dict(zip(("#8aadf4", "#a6da95", "#eed49f", "#939ab7", "#c6a0f6", "#f5bde6"),
                            ("Command", "String", "Variable", "Comment", "Parameter", "Number")))
    obj = json.loads(prompt.decode("utf-8-sig"))
    for segment in [s for block in obj["blocks"] for s in block["segments"]] + [
            obj["secondary_prompt"], obj["transient_prompt"]]:
        role = replacements.get(segment.get("foreground"))
        if role:
            segment["foreground"] = roles[role]
    return roles, encode(obj)


def generate(folder):
    # Rendered from the existing Matugen template. No shell interpolation of paths.
    script = (folder / "generate-theme-from-wallpaper.sh").read_bytes().replace(b"\r\n", b"\n")
    if b"TERMINAL_STAGE_V1" not in script:
        raise ValueError("Update the wallpaper generator before using it")
    with tempfile.TemporaryDirectory(dir=folder) as d:
        (Path(d) / "generate.sh").write_bytes(script)
        run = subprocess.run(["wsl.exe", "-d", "Ubuntu", "--", "sh", "-c",
                              'exec sh "$(wslpath -u "$1")/generate.sh" "$1"', "sh", d],
                             stdin=subprocess.DEVNULL, capture_output=True, timeout=65)
        if run.returncode:
            raise ValueError((run.stderr or run.stdout).decode(errors="replace")[-500:])
        theme = (Path(d) / "themes/generated.toml").read_bytes()
        palette = (Path(d) / "generated_palette.json").read_bytes()
        obj = json.loads(palette)
        if not {"text", "base", "blue", "mantle"} <= obj.keys() or any(
                not re.fullmatch("#[0-9a-fA-F]{6}", str(v)) for k, v in obj.items() if k != "none"):
            raise ValueError("Incomplete Matugen palette")
        scheme(theme)
        return theme, palette


def plan(home, requested=None, wallpaper=False):
    folder = home / ".config/wezterm"
    state = folder / "terminal-sync"
    active = folder / "active_scheme.toml"
    old = read(active)
    legacy = (read(folder / "theme") or b"").decode("utf-8-sig").strip()
    current = tomllib.loads((old or b"").decode("utf-8-sig")).get("theme") or legacy or DEFAULT
    restore = requested == "--previous"
    if requested == "--previous":
        requested = (state / "previous").read_text().strip()
    name = "generated" if wallpaper else (requested or current)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}", name):
        raise ValueError("Unsupported theme identifier")
    source = folder / "themes" / (name + ".toml")
    changes = {}

    def put(path, data):
        changes[path] = (read(path), data)

    if wallpaper or (restore and current == name == "generated"):
        if wallpaper:
            raw, palette = generate(folder)
        else:
            raw = (state / "previous.toml").read_bytes()
            palette = (state / "previous.json").read_bytes()
        if current == "generated" and source.exists() and (folder / "generated_palette.json").exists():
            put(state / "previous.toml", source.read_bytes())
            put(state / "previous.json", (folder / "generated_palette.json").read_bytes())
            put(state / "previous", b"generated\n")
        put(source, raw)
        put(folder / "generated_palette.json", palette)
    else:
        raw = source.read_bytes()
    colors = scheme(raw)
    opacity = float((read(folder / "opacity") or b"0.60").strip())
    if not 0 <= opacity <= 1:
        raise ValueError("Invalid opacity")
    wt = home / WT
    if wt.exists():
        original = wt.read_bytes()
        changes[wt] = (original, terminal(original, colors, opacity))
    roles, prompt = adapters(colors, (home / ".config/powershell/druzh.omp.json").read_bytes())
    put(state / "prompt.omp.json", prompt)
    fzf = (f"--color=fg:{roles['Default']},bg:-1,fg+:{colors['brightWhite']},"
           f"bg+:{roles['Selection']},hl:{roles['Command']},hl+:{roles['Type']},"
           f"pointer:{roles['Parameter']},prompt:{roles['String']},border:{roles['Comment']}")
    put(state / "fzf.txt", (fzf + "\n").encode())
    put(state / "roles.json", encode(roles))
    # WSL reads this via one directory symlink. No per-tab shell process.
    if name == "generated":
        editor = json.loads(palette if wallpaper or (restore and current == name)
                            else (folder / "generated_palette.json").read_bytes())
    else:
        editor = dict(none="NONE", base=colors["background"], text=colors["foreground"],
                      surface0=colors["selectionBackground"], surface1=colors["black"],
                      overlay1=colors["brightBlack"], subtext1=colors["white"],
                      mauve=colors["purple"], lavender=colors["brightBlue"], pink=colors["brightPurple"],
                      teal=colors["cyan"], sky=colors["brightCyan"], peach=colors["brightYellow"],
                      **{k: colors[k] for k in ("blue", "green", "yellow", "red")})
    put(state / "editor.json", encode({"theme": name, "palette": editor}))
    put(state / "roles.txt", "".join(f"{key}={value}\n" for key, value in roles.items()).encode())
    if current != name and re.fullmatch(r"[A-Za-z0-9_-]+", current) and (folder / "themes" / (current + ".toml")).is_file():
        put(state / "previous", (current + "\n").encode())
    put(folder / "theme", (name + "\n").encode())
    changes[active] = (old, f'theme = "{name}"\n'.encode())
    return name, changes


def main():
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--theme")
    action.add_argument("--generate", action="store_true")
    action.add_argument("--previous", action="store_true")
    args = parser.parse_args()
    home = Path.home()
    state = home / ".config/wezterm/terminal-sync"
    state.mkdir(exist_ok=True)
    with locked(state):
        name, changes = plan(home, "--previous" if args.previous else args.theme, args.generate)
        count = commit(changes)
    print(f"{name}: {count} files updated")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit(str(error))
