"""Run with python -I -B provision/windows/test_home_pc.py on Windows."""
import runpy
import tempfile
from pathlib import Path

module = runpy.run_path(str(Path(__file__).with_name("home_pc.py")))
with tempfile.TemporaryDirectory() as tmp:
    ssh = Path(tmp) / "ssh"
    restore = module["restore"]
    restore.__globals__["SSH"] = ssh
    raw = b'{"config":"YWJj","id_ed25519":"YWJj"}'
    phrase = b'only synthetic test data\n'
    blob = module["wrap"](raw, phrase)
    assert b"YWJj" not in blob
    assert module["unwrap"](blob, phrase) == raw
    restore(raw)
    assert (ssh / "id_ed25519").read_bytes() == b"abc"
    (ssh / "config").write_bytes(b"keep")
    restore(raw)
    assert (ssh / "config").read_bytes() == b"keep"
    try:
        restore(b'{"../bad":"YWJj"}')
    except SystemExit:
        pass
    else:
        raise AssertionError("unexpected file accepted")
print("Home PC recovery OK")
from unittest.mock import patch
new_password = module["new_password"]
valid = b"1234567890abcdef\n"
with patch.dict(new_password.__globals__, {"password": lambda prompt: next(entries)}):
    entries = iter([b"1234567890abcde\n", valid, b"mismatch\n", valid, valid])
    assert new_password() == valid
print("Length and confirmation retries OK")
