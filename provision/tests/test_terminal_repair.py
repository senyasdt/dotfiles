"""Regression tests for an existing Windows install and a customised WSL profile."""
import ast
import base64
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

    def test_frieren_payload(self):
        src=(ROOT/"dot_config/wezterm/executable_tab_bar.lua").read_text(encoding="utf8")
        art=src[src.index("local function png_base64"):src.index("function M.setup(config)")]
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            folder=path/".config/wezterm"
            folder.mkdir(parents=True)
            png=(ROOT/"dot_config/wezterm/frieren.png").read_bytes()
            (folder/"frieren.png").write_bytes(png)
            lua("local wezterm={target_triple='windows',GLOBAL={},home_dir="+json.dumps(path.as_posix())+"}\n"+art+r"""
local pane={id=0,y=15,paints=0}
function pane:pane_id() return self.id end
function pane:get_cursor_position() return {y=self.y} end
function pane:is_alt_screen_active() return self.alt end
function pane:get_dimensions() return {cols=82,viewport_rows=27} end
function pane:get_lines_as_text() return "\n\n                            druzh@homepc\n\n                            OS      Ubuntu\n                            Kernel  6\n                            CPU     x86\n                            Shell   zsh\n                            RAM     32\n\n                            ● ● ●\n\n" end
function pane:inject_output(v)
  assert(not self.alt)
  self.paints=self.paints+1
  local f=assert(io.open(wezterm.home_dir.."/payload","wb"))
  f:write(v)
  f:close()
end
paint_welcome(pane)
assert(pane.paints==1)
local function ticks(n) for _=1,n do paint_welcome(pane) end end
ticks(80)
assert(pane.paints==1)
for i=1,3 do
  pane.alt=true
  ticks(100)
  assert(pane.paints==i)
  pane.alt=false
  ticks(10)
  assert(pane.paints==i+1)
end
pane.y=18
ticks(40)
assert(pane.paints==5)
pane.id=2
pane.y=21
ticks(10)
assert(pane.paints==5)
pane.id=0
local banner=pane.get_lines_as_text
function pane:get_lines_as_text() return banner(self):gsub("                            OS","command output              OS") end
ticks(10)
assert(pane.paints==5)
pane.y=1
function pane:get_lines_as_text() return "$ " end
ticks(80)
assert(pane.paints==5)
""")
            stream=(path/"payload").read_bytes()
            self.assertTrue(stream.startswith(b"\x1b7\x1b[2;5H"))
            self.assertTrue(stream.endswith(b"\x07\x1b8"))
            self.assertEqual(base64.b64decode(stream.split(b":",1)[1][:-3],validate=True),png)


if __name__=="__main__":
    unittest.main()
