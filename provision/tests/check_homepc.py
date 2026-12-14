"""Offline rehearsal in an empty destination. Never run installers or SSH hooks."""
from pathlib import Path
import hashlib, json, os, subprocess, tempfile, sys
src=Path(__file__).resolve().parents[2]
win=src/'provision/windows'
env=dict(os.environ,CHEZMOI_PROFILES='full,desktop',WINDOWS_DESKTOP_BAR='yasb',WINDOWS_DESKTOP_THEME='catppuccin',WINDOWS_DESKTOP_WM='Leopard')
env.pop('CI',None)
with tempfile.TemporaryDirectory() as path:
    root=Path(path)
    dest=root/'home'
    dest.mkdir()
    cfg=root/'empty.toml'
    cfg.write_text('')
    args=['chezmoi','--config',cfg,'--persistent-state',root/'state.db','--cache',root/'cache','--source',src,'--destination',dest,'--no-tty']
    def run(*a):
        return subprocess.check_output(args+list(a),env=env).decode('utf8')
    run('apply','--exclude','externals,scripts')
    assert not run('status','--exclude','externals,scripts').strip()
    for _ in range(2):
        subprocess.run(['pwsh','-NoProfile','-File',win/'Connect-Neovim.ps1','-LocalRoot',dest/'AppData/Local'],check=True)
    for n in ['Restore-HOMEPC.cmd','provision','.ssh','key.txt.age','.git','archive','AGENTS.md']:
        assert not (dest/n).exists(),n
    for n in ['.config/desktop-customization/yasb-catppuccin/DesktopBridge.cs','.config/autohotkey/mydockfinder-hotkeys.ahk','.config/desktop-customization/keyboard-layout-guard/LayoutGuard.cs','AppData/Roaming/zmk-yasb/config.json','AppData/Roaming/vial-helper/config.toml','AppData/Roaming/FlowLauncher/Plugins/PersonalAppLibrary-1.0.0/LibraryPlugin.cs','.config/yasb/scripts/Add-VpnDomainGui.ps1']:
        assert (dest/n).is_file(),n
    # Redirect the Python process home to this test target.
    subprocess.run([sys.executable,'-I','-B',dest/'.config/wezterm/terminal_theme.py','--theme','nord-cold-grey'],env=dict(env,USERPROFILE=str(dest)),check=True)
    assert (dest/'.config/wezterm/terminal-sync/roles.json').exists()
    layouts=win/'keyboard-layouts'
    for item in json.loads((layouts/'manifest.json').read_text())['layouts']:
        for f in item['files']+[dict(path=item['source'],sha256=item['sourceSha256'])]:
            assert hashlib.sha256((layouts/f['path']).read_bytes()).hexdigest()==f['sha256'],f['path']
    assert hashlib.sha256((win/'Group-Dock.py').read_bytes()).hexdigest()=='5fe4d744337c1e0eed9d8071c13fedc76d85483b31365b493ee932cf634004af'
    print('PASS: empty home, repeat status, desktop, HID, layouts, terminal.',sum(f.is_file() for f in dest.rglob('*')),'files')
