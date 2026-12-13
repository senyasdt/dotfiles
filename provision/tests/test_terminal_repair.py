"""Regression tests for an existing Windows install and a customised WSL profile."""
import ast
import re
import json
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT / "provision/windows"))
import install_terminal_theme as install
import terminal_wsl as wsl


def packet():
    with patch.object(install.sp, "run") as run:
        install.wsl(Path.home(), False)
        line = run.call_args.kwargs["input"].decode().splitlines()[1]
        return json.loads(ast.literal_eval(line[len("sys.stdin=io.StringIO("):-1]))


def lua(code):
    sp.run(["nvim","-u","NONE","-i","NONE","--headless","-n","-l","-"],input=code.encode(),check=True)


class Recovery(unittest.TestCase):
    def test_custom_zsh(self):
        data = packet()
        custom = "# local\n" + install.base(install.ZSH).decode() + "\nexport KEEP=42\n"
        result = wsl.merge_zsh(custom,data["znew"])
        self.assertIn("export KEEP=42", result)
        self.assertEqual(result,wsl.merge_zsh(result,data["znew"]))
        self.assertIsNone(wsl.merge_zsh("custom loader",data["znew"]))

    def test_modules(self):
        data=packet()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            shared=path/"terminal-sync"
            shared.mkdir()
            (shared/"editor.json").write_text(json.dumps({"theme":"nord-cold-grey","palette":{"base":"#24272d","text":"#d8dee9","blue":"#8ca9cc"}}))
            (path/"panel-tone.txt").write_text("#2D3035\n")
            config=path/"lua/config"
            config.mkdir(parents=True)
            shutil.copyfile(ROOT/"nvim-full/lua/config/cold_grey_palette.lua",config/"cold_grey_palette.lua")
            for file,edits in data["modules"].items():
                text=install.base("nvim-full/lua/config/"+file).decode()
                merged=wsl.merge_lua(text,edits)
                self.assertEqual(merged,wsl.merge_lua(merged,edits))
                (config/file).write_bytes(merged.replace("~/.config/wezterm",path.as_posix()).encode())
            lua("vim.opt.rtp:prepend("+json.dumps(path.as_posix())+")\n"+"""
vim.env.WSL_DISTRO_NAME="Ubuntu"
local sync=require("config.theme_sync")
vim.g.colors_name="catppuccin-macchiato"
vim.wait(480)
assert(require("config.background_mode").backdrop({blend=40}).blend==100)
assert(vim.api.nvim_get_hl(0,{name="WhichKeyNormal"}).bg==0x2d3035)
"""+data["probe"].replace("~/.config/wezterm",path.as_posix()))

    def test_goldfish(self):
        art=(ROOT/install.FISH).read_text(encoding="ascii")
        rows=re.sub(r"\$[1-5]", "", art).splitlines()
        self.assertEqual(len(rows),16)
        self.assertLessEqual(max(map(len,rows)),24)
        self.assertNotIn(chr(27),art)
        for path in (install.PROFILE,install.WELCOME):
            self.assertIn("goldfish.txt",(ROOT/path).read_text(encoding="utf8"))


    @unittest.skipUnless(sys.platform == "win32" and shutil.which("pwsh") and shutil.which("fastfetch"),
                         "Windows Fastfetch and PowerShell required")
    def test_goldfish_closed_stdin(self):
        script = r"""
$ErrorActionPreference = 'Stop'
$src = Get-Content -Raw -Encoding utf8 dot_config/powershell/profile.ps1
$start = $src.IndexOf('function Show-GoldfishBanner')
$end = $src.IndexOf('function Show-WorkstationInfo')
. ([scriptblock]::Create($src.Substring($start, $end-$start)))
$art = (Resolve-Path dot_config/wezterm/goldfish.txt).Path
Set-Location ([Environment]::SystemDirectory)
Show-GoldfishBanner -Art $art
exit $LASTEXITCODE
"""
        out=sp.run(["pwsh","-NoProfile","-NonInteractive","-Command",script],cwd=ROOT,
                   stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.PIPE,check=True)
        self.assertNotIn(b"failed to parse",out.stdout+out.stderr)
        rows=re.sub(rb"\x1b\[[0-9;]*m",b"",out.stdout).splitlines()
        self.assertIn(b"@",rows[5][28:])
        self.assertIn(b"Windows",rows[7][28:])
        for i,line in enumerate((ROOT/install.FISH).read_text().splitlines(),1):
            self.assertEqual(rows[i][2:26].rstrip(),re.sub(r"\$[1-5]","",line).rstrip().encode())

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell required")
    def test_powershell_idle(self):
        sp.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command",
                "./provision/tests/goldfish_idle.ps1"], cwd=ROOT, check=True, stdout=sp.PIPE)

    def test_fish_animation(self):
        src=(ROOT/install.TAB).read_text(encoding="utf8")
        engine=src[src.index("local fish\n"):src.index("function M.setup(config)")]
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/".config/wezterm"
            folder.mkdir(parents=True)
            for rel in (install.FISH,install.MOTION):
                shutil.copy(ROOT/rel,folder)
            lua("local home="+json.dumps(Path(tmp).as_posix())+"\nlocal decode=vim.json.decode\ntable.unpack=table.unpack or unpack\n"+r"""local now = 0
local wezterm = {GLOBAL={}, home_dir=home, json_parse=decode, strftime=function() return tostring(now) end}
local pane={alt=false, writes=0}
function pane:pane_id() return 0 end
function pane:is_alt_screen_active() return self.alt end
function pane:get_dimensions() return {cols=80,viewport_rows=24} end
function pane:get_cursor_position() return {y=18} end
function pane:get_lines_as_text()
  if self.blank then return string.rep("\n",19) end
  local rows={""}
  for i=1,16 do
    rows[i+1]="  "..self.banner:sub(24*i-23,24*i).."  "..(({[7]="OS Ubuntu",[8]="Kernel Linux",[11]="RAM 32"})[i] or "")
  end
  return table.concat(rows,"\n")
end
function pane:inject_output(data)
  self.writes=self.writes+1
  self.last=data
  assert(data:sub(1,2)=="\27".."7" and data:sub(-2)=="\27".."8")
  for y,x,c in data:gmatch("\27%[(%d+);(%d+)H\27%[1;%d+m(.)") do
    local j=(tonumber(y)-2)*24+tonumber(x)-2
    assert(j>=1 and j<=384)
    self.banner=self.banner:sub(1,j-1)..c..self.banner:sub(j+1)
  end
end
"""+engine+r"""local motion=load_fish()
pane.banner=motion.frames[1]
for i=0,8 do
  now=i*300
  animate_fish(pane)
  assert(pane.banner==motion.frames[i%8+1], "frame "..i)
end
assert(pane.writes==8)
now=2699; animate_fish(pane); assert(pane.writes==8)
now=2700; animate_fish(pane); assert(pane.writes==9)
pane.alt=true; now=3000; animate_fish(pane); assert(pane.writes==9)
pane.alt=false; pane.banner=motion.frames[1]; animate_fish(pane); assert(pane.writes==10)
pane.banner="x"..pane.banner:sub(2); now=3300; animate_fish(pane); assert(pane.writes==10)
assert(io.open(welcome_marker,"w")):close()
animate_fish(pane); assert(pane.writes==10)
pane.banner=motion.frames[1]
animate_fish(pane); assert(pane.writes==11 and pane.last:find("\27[2K",1,true))
pane.blank=true
animate_fish(pane); assert(pane.writes==11)
assert(os.remove(welcome_marker))
animate_fish(pane); assert(pane.writes==12 and pane.last:gsub("\27%[[%d;]*m",""):find("OS Ubuntu",1,true))
""")


if __name__=="__main__":
    unittest.main()
