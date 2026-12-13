"""Opt-in Windows SSH recovery. Only ciphertext is written in the checkout."""
from contextlib import contextmanager
from getpass import getpass
import argparse
import base64
import json
import os
from pathlib import Path
import re
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
VAULT = HERE / "home-pc.age.json"
SSH = Path.home() / ".ssh"
FILES = ("config", "known_hosts", "known_hosts_dell", "vpn_known_hosts",
         "id_ed25519", "id_ed25519.pub", "id_ed25519_dell_homepc",
         "id_ed25519_dell_homepc.pub", "known_hosts_home_pc",
         "id_ed25519_lan_homepc", "id_ed25519_lan_homepc.pub",
         "id_ed25519_vpn", "id_ed25519_vpn.pub")
OPTIONS = ["-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
           "-oUpdateHostKeys=no", "-oConnectTimeout=5", "-oForwardAgent=no",
           "-oClearAllForwardings=yes", "-oPermitLocalCommand=no"]


def enabled():
    return os.name == "nt" and {"full", "home-pc"} <= set(
        os.getenv("CHEZMOI_PROFILES", "").split(","))


def check_path(path):
    if path.is_symlink() or getattr(path.lstat(), "st_file_attributes", 0) & 1024:
        raise SystemExit("Refusing reparse point: " + path.name)


def snapshot():
    check_path(SSH)
    data = {}
    for name in FILES:
        path = SSH / name
        if path.exists():
            check_path(path)
            data[name] = base64.b64encode(path.read_bytes()).decode()
    for name in ("id_ed25519", "id_ed25519_dell_homepc"):
        if not data.get(name) or not data.get(name + ".pub"):
            raise SystemExit("Missing SSH pair: " + name)
    for name in ("id_ed25519_lan_homepc", "id_ed25519_vpn"):
        if (name in data or name + ".pub" in data) and not (
                data.get(name) and data.get(name + ".pub")):
            raise SystemExit("Incomplete SSH pair: " + name)
    return json.dumps(data, sort_keys=True).encode()


def owner_sid():
    user = sp.check_output(["whoami", "/user", "/fo", "csv", "/nh"])
    return re.search(rb"S-1-[0-9-]+", user)[0].decode()


@contextmanager
def protected(parent=None):
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        sid = owner_sid()
        sp.run(["icacls", tmp, "/inheritance:r", "/grant:r",
                "*" + sid + ":(OI)(CI)F"], check=True, stdout=sp.DEVNULL)
        yield Path(tmp)


def crypt(directory, action, data):
    key = directory / "identity"
    recipient = sp.check_output(["chezmoi", "age-keygen", "-y", key]).decode().strip()
    cfg = directory / "local.toml"
    cfg.write_text('encryption = "age"\n[age]\nidentity = ' + json.dumps(key.as_posix())
                   + '\nrecipient = ' + json.dumps(recipient), encoding="utf8")
    return sp.check_output(["chezmoi", "-c", cfg, action], input=data)


def wrap(raw, phrase):
    with protected() as directory:
        key = directory / "identity"
        wrapped = directory / "wrapped"
        sp.run(["chezmoi", "age-keygen", "-o", key], check=True, stderr=sp.DEVNULL)
        sp.run(["chezmoi", "age", "encrypt", "--no-tty", "-p", "-o", wrapped, key],
               input=phrase * 2, stdout=sp.DEVNULL, check=True)
        payload = crypt(directory, "encrypt", raw)
        return json.dumps([wrapped.read_bytes().decode("ascii"), payload.decode("ascii")]).encode()


def unwrap(blob, phrase):
    wrapped, payload = json.loads(blob)
    with protected() as directory:
        path = directory / "wrapped"
        path.write_bytes(wrapped.encode("ascii"))
        sp.run(["chezmoi", "age", "decrypt", "--no-tty", "-p", "-o",
                directory / "identity", path], input=phrase, stdout=sp.DEVNULL, check=True)
        return crypt(directory, "decrypt", payload.encode("ascii"))


def password(prompt="Home PC passphrase: "):
    # Hooks may redirect stdin. Windows getpass uses the console.
    try:
        with open("CONIN$", "rb") as console:
            if not console.isatty():
                raise OSError
    except OSError:
        raise SystemExit("Run in an interactive Windows terminal")
    while True:
        value = getpass(prompt)
        if value.strip() and value == value.strip() and value.isprintable():
            return value.encode("utf8") + b"\n"
        print("Use printable characters without leading or trailing spaces.")


def new_password():
    while True:
        phrase = password("New Home PC passphrase (16+ characters): ")
        if len(phrase.decode().strip()) < 16:
            print("Too short. Please try again.")
            continue
        if password("Confirm Home PC passphrase: ") == phrase:
            return phrase
        print("Passphrases did not match. Please try again.")


def save():
    raw = snapshot()
    print("Included:", ", ".join(json.loads(raw)), flush=True)
    if input("Type SAVE to encrypt this selection: ") != "SAVE":
        raise SystemExit("Cancelled")
    phrase = new_password()
    blob = wrap(raw, phrase)
    if unwrap(blob, phrase) != raw:
        raise SystemExit("Verification failed")
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        path = Path(tmp) / "check.age"
        path.write_bytes(blob)
        path.replace(VAULT)
    print("Verified encrypted SSH snapshot. No git push performed.")


def restore(raw):
    data = json.loads(raw)
    if not data or set(data) - set(FILES):
        raise SystemExit("Unexpected recovery entry")
    files = {SSH / n: base64.b64decode(v, validate=True) for n, v in data.items()}
    SSH.mkdir(exist_ok=True)
    check_path(SSH)
    conflicts = set()
    for path, value in files.items():
        if path.exists():
            check_path(path)
            if path.read_bytes() != value:
                print("Preserving different existing file:", path.name)
                if path.name.startswith("id_"):
                    base = path.name.removesuffix(".pub")
                    conflicts.update((base, base + ".pub"))
    # Windows rename refuses collisions. Set explicit permissions at the final path.
    with protected(SSH) as tmp:
        sid = owner_sid()
        for path, value in files.items():
            if path.exists() or path.name in conflicts:
                continue
            stage = Path(tmp) / path.name
            # TemporaryDirectory may grant OWNER RIGHTS, rejected by OpenSSH.
            stage.touch(exist_ok=False)
            stage.write_bytes(value)
            os.rename(stage, path)
            sp.run(["icacls", path, "/inheritance:r", "/grant:r", "*" + sid + ":F"],
                   stdout=sp.DEVNULL, check=True)
            sp.run(["icacls", path, "/remove:g", "*S-1-3-4"],
                   stdout=sp.DEVNULL, check=True)
            if path.name == "config" and SSH == Path.home() / ".ssh":
                sp.run(["ssh", "-G", "localhost"], stdout=sp.DEVNULL, check=True)
            print("Restored:", path.name)


def configured_hosts():
    hosts = ["dell", "git@github.com"]
    path = SSH / "config"
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            fields = line.split("#", 1)[0].split()
            if len(fields) >= 2 and fields[0].lower() == "host":
                alias = fields[1]
                if re.fullmatch(r"pi|openwrt|vpn-[a-z0-9-]+", alias) and alias not in hosts:
                    hosts.append(alias)
    return hosts


def audit():
    for host in configured_hosts():
        result = sp.run(["ssh", *OPTIONS, "-T", host, "cat /proc/sys/kernel/hostname"] if "@" not in host
                        else ["ssh", *OPTIONS, "-T", host], capture_output=True)
        ok = result.returncode == 0 or (host == "git@github.com" and
                                        b"successfully authenticated" in result.stderr)
        print(host, "OK" if ok else "unverified")
    wsl = Path(os.environ["SystemRoot"]) / "System32/wsl.exe"
    # Read literal aliases only. Never execute commands from a WSL config.
    result = sp.run([wsl, "-e", "sh", "-c",
                     'test -r ~/.ssh/config && grep -iE "^[[:space:]]*Host[[:space:]]" ~/.ssh/config'],
                    capture_output=True)
    if result.returncode:
        check = sp.run([wsl, "-e", "sh", "-c",
                        'if test -r ~/.ssh/config; then echo readable; '
                        'elif test -e ~/.ssh/config; then echo inaccessible; '
                        'else echo missing; fi'], capture_output=True)
        print("WSL config:", {b"readable": "no literal Host entries",
                              b"missing": "missing", b"inaccessible": "unreadable"}
              .get(check.stdout.strip(), "WSL unavailable"))
    for line in result.stdout.decode(errors="replace").splitlines():
        for alias in line.split()[1:]:
            if alias.startswith("#"):
                break
            if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", alias):
                print("WSL alias:", alias)
    for target in ("root@192.168.1.1", "raspi@192.168.1.132"):
        test = sp.run([wsl, "-e", "ssh", "-F", "/dev/null", *OPTIONS,
                       target, "cat /proc/sys/kernel/hostname"], capture_output=True)
        if not test.returncode:
            print(target, "WSL default login OK")
            continue
        reason = next((label for marker, label in (
            (b"REMOTE HOST IDENTIFICATION HAS CHANGED", "host key changed"),
            (b"Host key verification failed", "host key not verified"),
            (b"Permission denied", "authentication rejected"),
            (b"timed out", "timeout"), (b"refused", "connection refused"),
            (b"No route", "no route")) if marker in test.stderr), "unverified")
        print(target, "WSL default login:", reason)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["audit", "save", "restore"])
    action = parser.parse_args().action
    if action == "audit":
        audit()
    elif not enabled():
        raise SystemExit("Requires Windows CHEZMOI_PROFILES=full,desktop,home-pc")
    elif action == "save":
        save()
    elif VAULT.is_file():
        restore(unwrap(VAULT.read_bytes(), password()))
    else:
        raise SystemExit("No home-pc.age.json snapshot. Run save on the original PC first.")
