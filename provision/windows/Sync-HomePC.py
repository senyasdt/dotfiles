"""HOMEPC: python Sync-HomePC.py [--sync]. Default audits an isolated source tree."""
from pathlib import Path
import argparse, hashlib, json, os, re, shutil, subprocess, tempfile, sys, runpy
H=Path.home()
D='dot_config/desktop-customization/'
Y=D+'yasb-catppuccin/'
L=D+'leopardwm-test/'
F='AppData/Roaming/FlowLauncher/'
P=F+'Plugins/PersonalAppLibrary-1.0.0/'
W='provision/windows/'
T='AppData/Local/Packages/Microsoft.WindowsTerminal_8wekyb3d8bbwe/LocalState/settings.json'
def check(ok,msg):
    if not ok: raise RuntimeError(msg)
def read(p):return p.read_text('utf-8-sig')
def data(p):return json.loads(read(p))
def encode(x):return (json.dumps(x,ensure_ascii=False,indent=2)+'\n').encode()
def live(n):return H/n.replace('dot_config/','.config/',1)
def run(args,**kw):
    return subprocess.run(args,check=True,stdout=subprocess.PIPE,**kw).stdout.decode('utf-8-sig').strip()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def build(root,out,dock):
    flow=H/'AppData/Local/FlowLauncher'
    app=flow/'app-2.1.4'
    if not app.is_dir():
        app=max(flow.glob('app-*/Flow.Launcher.Plugin.dll'),key=lambda x:x.stat().st_mtime).parent
    sdk=Path(os.environ['ProgramFiles'])/'dotnet/sdk'
    compiler=max(sdk.glob('*/Roslyn/bincore/csc.dll'),key=lambda x:x.stat().st_mtime)
    refs='System.Private.CoreLib System.Runtime System.Collections System.Linq System.ObjectModel System.ComponentModel System.ComponentModel.Primitives System.Diagnostics.Process System.Text.Json System.Text.RegularExpressions System.Xaml WindowsBase PresentationCore PresentationFramework UIAutomationTypes Flow.Launcher.Plugin System.Runtime.Extensions System.Memory System.Threading System.Runtime.InteropServices System.Private.Uri System.IO.FileSystem System.Console System.ComponentModel.TypeConverter'
    dll='Flow.Launcher.Plugin.PersonalLibrary.dll'
    out.mkdir(exist_ok=True,parents=True)
    subprocess.run([sdk.parent/'dotnet.exe',compiler,'-nologo','-noconfig','-nostdlib','-target:library','-deterministic','-optimize+','-out:'+str(out/dll),*['-r:'+str(app/(n+'.dll')) for n in refs.split()],root/P/'LibraryPlugin.cs'],check=True)
    check((out/dll).stat().st_size>4096,'Flow plugin build failed')
    print('Flow plugin built against',app.name)
    mod=runpy.run_path(str(root/W/'Group-Dock.py'))
    if not (mod['BASE']/mod['LIB']).is_file() or sha(mod['BASE']/mod['LIB'])!=mod['EXPECTED']:
        print('WARNING: original YASB version differs; keeping standard taskbar');return
    if sys.version_info[:2]!=(3,14):
        print('WARNING: Explorer grouping requires Python 3.14');return
    if dock.exists():print('Keeping existing grouped dock');return
    with tempfile.TemporaryDirectory(dir=dock.parent) as tmp:
        new=Path(tmp)/'grouped'
        mod['build'](new)
        new.rename(dock)
    print('Grouped Explorer build verified')
def restore(root):
    check((live(P)/'LibraryPlugin.cs').read_bytes()==(root/P/'LibraryPlugin.cs').read_bytes() or read(live(P)/'LibraryPlugin.cs')==read(root/P/'LibraryPlugin.cs'),'Flow source not applied')
    with tempfile.TemporaryDirectory(dir=live(P)) as temp:
        temp=Path(temp)
        build(root,temp,H/'AppData/Local/YASB-Grouped-2.0.9')
        dll=next(temp.glob('*.dll'))
        dest=live(P)/dll.name
        if not dest.exists() or sha(dest)!=sha(dll):os.replace(dll,dest)
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--sync',action='store_true')
    ap.add_argument('--restore-components',action='store_true')
    args=ap.parse_args()
    src=Path(run(['chezmoi','source-path'])).resolve()
    check(src==(H/'.local/share/chezmoi').resolve(),'Unexpected source directory')
    if args.restore_components:
        restore(src);return
    edits={};original={}
    def put(k,v):
        f=src/k
        check(f.resolve().is_relative_to(src),'Outside source')
        old=f.read_bytes() if f.exists() else None
        if isinstance(v,str):
            if old and b'\r\n' in old:v=v.replace('\r\n','\n').replace('\n','\r\n')
            v=v.encode('utf-8-sig' if old and old.startswith(b'\xef\xbb\xbf') else 'utf8')
        if v!=old:edits[k]=v;original[k]=old
    def text(k):return edits[k].decode('utf-8-sig') if k in edits else read(src/k)
    def patch(k,a,b):
        s=text(k)
        if b in s and a not in s:return
        if b in s and a in b:return
        check(s.count(a)==1,'Unexpected source layout: '+k+' '+a[:25])
        put(k,s.replace(a,b))
    # Never import whole profile trees, local service credentials or activity databases.
    for k in [Y+'config.yaml',Y+'DesktopBridge.cs',Y+'Sync-Apps.ps1',L+'config.toml',L+'Install-LeopardWM.ps1',F+'Themes/SoftLibrary.xaml',P+'LibraryPlugin.cs',P+'plugin.json',P+'library.png']:
        v=live(k).read_bytes()
        if not k.endswith('.png'):
            check(not re.search(rb'(?i)(?:authorization: bearer|private key-----|(?:password|token|api_key)\s*[:=]\s*["\x27][^"\x27]{6,})',v),'Review sensitive content: '+k)
        put(k,v)
    release=data(live(L+'runtime/release.json'))
    check(release['version']=='0.4.4' and release['archiveSha256'].lower() in text(L+'Install-LeopardWM.ps1').lower(),'Leopard release mismatch')
    for n,digest in release['hashes'].items():
        check(sha(live(L+'runtime/'+release['directory']+'/'+n))==digest.lower(),'Leopard integrity: '+n)
    k=Y+'launchpad-layout.json'
    layout=data(live(k));cat=data(H/'.config/yasb/launchpad/apps.json')
    def key(t):return ' '.join(t.split()).casefold()
    entries={}
    for row in cat+layout['entries']:
        name=row['title'];group=row.get('group') or ''
        if key(name) not in entries:entries[key(name)]=dict(title=name,group=group,order=len(entries))
    layout['entries']=list(entries.values());put(k,encode(layout))
    k=F+'Settings/Settings.json'
    base=data(src/k);cur=data(live(k))
    check(cur['Hotkey']=='' and cur['Theme']=='SoftLibrary','Review Flow hotkey and theme first')
    for field in ['Hotkey','UseSound','WindowSize','Theme','LastQueryMode','ShowHomePage','ItemHeightSize','MaxResultsToShow','BackdropType','HideOnStartup','StartFlowLauncherOnSystemStartup']:
        base[field]=cur[field]
    for plugin in cur['PluginSettings']['Plugins'].values():
        if plugin['ID'] in ('465374542e644ba5bcc98c2593731363','791FC278BA414111B8D1886DFE447410'):
            base['PluginSettings']['Plugins'][plugin['ID']]=plugin
    for a in cur['CustomShortcuts']:
        if a['Value'] in ('Bitwarden','ArtCraft Launcher','GearUP') and a not in base['CustomShortcuts']:base['CustomShortcuts'].append(a)
    put(k,encode(base))
    k=F+'Settings/MultipleTopMostRecord.json'
    pins=data(live(k))
    check(all(r.get('RecordKey') is None and not r.get('SubTitle') and r['PluginID']=='791FC278BA414111B8D1886DFE447410' for rows in pins['records'].values() for r in rows),'Review non-program pins')
    put(k,encode(pins))
    k=F+'Settings/Plugins/Flow.Launcher.Plugin.Program/Settings.json'
    put(k,encode({k:v for k,v in data(live(k)).items() if type(v)==bool or k in ('BuiltinSuffixesStatus','BuiltinProtocolsStatus')}))
    wt=data(src/T);now=data(live(T))
    wt['schemes']=now['schemes']
    wt['profiles']['defaults']=now['profiles']['defaults']
    for profile in wt['profiles']['list']:
        match=next((p for p in now['profiles']['list'] if p['guid']==profile['guid']),None)
        if match:
            for attr in ('colorScheme','font','intenseTextStyle','opacity','useAcrylic','padding','cursorShape','antialiasingMode'):
                if attr in match:profile[attr]=match[attr]
    put(T,encode(wt))
    patch(D+'appearance/Manage-Appearance.ps1','defaults=[pscustomobject]@{colorScheme=$palette.name;opacity=88','defaults=[pscustomobject]@{colorScheme=$(if($settings.profiles.defaults.colorScheme -eq "Dotfiles Sync"){"Dotfiles Sync"}else{$palette.name});opacity=88')
    for k in ('AppData/Roaming/Code/User/settings.json',D+'appearance/vscode.json'):
        patch(k,'"workbench.colorTheme": "Default Dark Modern"','"workbench.colorTheme": "Dark Modern"')
    dock=H/'WorkingFolder/Group-Dock.py'
    if not dock.exists():dock=src/W/'Group-Dock.py'
    check(sha(dock)=='5fe4d744337c1e0eed9d8071c13fedc76d85483b31365b493ee932cf634004af','Review Group-Dock revision')
    put(W+'Group-Dock.py',dock.read_bytes())
    put(W+'Sync-HomePC.py',Path(__file__).read_bytes())
    patch(W+'install.ps1',"if($Theme -eq 'catppuccin'){$wingetPackages=@($wingetPackages|Where-Object {$_ -ne 'Flow-Launcher.Flow-Launcher'})}","if($desktop -and $Theme -eq 'catppuccin'){$wingetPackages+=@('Microsoft.DotNet.SDK.10','Python.Python.3.14')}")
    patch(W+'install.ps1','    winget install --id $Id --exact --accept-source-agreements --accept-package-agreements',"""    $pin=@()
    if($Theme -eq 'catppuccin' -and $Id -eq 'AmN.yasb'){$pin=@('--version','2.0.9')}
    winget install --id $Id --exact --accept-source-agreements --accept-package-agreements @pin
    if($LASTEXITCODE -notin @(0,3010) -and $pin.Count){
        Write-Warning 'YASB 2.0.9 unavailable; checking current WinGet version. Explorer grouping may be unavailable.'
        winget install --id $Id --exact --accept-source-agreements --accept-package-agreements
    }""")
    k=W+'restore.ps1'
    if '# HOMEPC components' not in text(k):
        patch(k,"    & (Join-Path $PSScriptRoot 'desktop.ps1') -Action Install",r"""    # HOMEPC components: build only for the selected desktop profile.
    if($Theme -eq 'catppuccin'){
        $py=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Programs\Python\Python314\python.exe'
        if(!(Test-Path $py)){$py='python'}
        & $py -B (Join-Path $PSScriptRoot 'Sync-HomePC.py') --restore-components
        if($LASTEXITCODE -ne 0){throw 'HOMEPC components failed. Close Flow and retry.'}
    }
    & (Join-Path $PSScriptRoot 'desktop.ps1') -Action Install""")
    for k in [W+'restore.ps1','provision/tests/Test-WindowManager.ps1',W+'README.md']:
        put(k,text(k).replace('0.3.4','0.4.4').replace('698e6e7346ff3ffd84aee3ebf502cf036a74d4804882758b439a820e0a5983b0',release['archiveSha256'].lower()))
    k='provision/tests/check_catppuccin_profile.py'
    if "'.config/autohotkey/mydockfinder-hotkeys.ahk']:" in text(k):
        patch(k,"    for name in ['.config/yasb/config.yaml','.config/yasb/styles.css','.config/autohotkey/mydockfinder-hotkeys.ahk']:","    assert '.config/autohotkey/mydockfinder-hotkeys.ahk' not in ignored\n    for name in ['.config/yasb/config.yaml','.config/yasb/styles.css']:")
    for k in ['AGENTS.md',W+'README.md']:
        if '## HOMEPC — восстановление рабочего стола' not in text(k):
            put(k,text(k).rstrip()+"""

## HOMEPC — восстановление рабочего стола

Для каждого изменения Windows, которое должно пережить переустановку, обновляй исходник chezmoi и проверяй восстановление. Файлы настроек должны входить в профиль full,desktop. Для программ, задач, служб, ассоциаций и автозапуска нужны повторяемая установка и проверка в provision/windows. Вноси правки в шаблон или генератор, если он создаёт рабочий файл. Не включай секреты, историю, кэши и данные приложений. Сообщай, что осталось ручным, и отличай локальные изменения от отправленных в Git.

Из корня dotfiles запусти python provision/windows/Sync-HomePC.py для сверки текущего HOMEPC. Ключ --sync обновляет только перечисленные в сценарии исходники, без общего apply и без отправки в Git. Перед синхронизацией проверь изменения в Git. После новой установки Windows сначала инициализируй репозиторий chezmoi. Для плана запусти ./provision/windows/restore.ps1 -Profiles full,desktop. Для восстановления на чистой системе закрой Flow и добавь -Apply. Сборка плагина использует SDK .NET и библиотеки установленного Flow. Отдельная группировка Проводника рассчитана на YASB 2.0.9 и Python 3.14. При несовместимости остаётся стандартная панель. Проверь одиночный Win, свободный Ctrl+Пробел, поиск, папки, док и автозапуск после входа. Отдельно проверь раскладки, HID-помощники и фоновые задачи. Для нового ПК необходима доступная копия актуального репозитория.
""")
    with tempfile.TemporaryDirectory(dir=H/'WorkingFolder' if (H/'WorkingFolder').is_dir() else None) as temp:
        stage=Path(temp)/'src';dest=Path(temp)/'fresh';dest.mkdir()
        for k in ['.chezmoiignore','.chezmoiignore.tmpl','.chezmoidata/windows-desktop.json',D+'desktop.json.tmpl',Y+'win-launchpad.ahk','dot_config/autohotkey/mydockfinder-hotkeys.ahk.tmpl','dot_config/autohotkey/creative_macropad.ahk','dot_config/autohotkey/zmk-text-replacements.ahk',*edits]:
            if k in edits:continue
            if (src/k).is_file():
                (stage/k).parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src/k,stage/k)
        for k in set(edits)|{W+'install.ps1',W+'restore.ps1',W+'Group-Dock.py',W+'Sync-HomePC.py',P+'LibraryPlugin.cs',P+'library.png',P+'plugin.json',F+'Themes/SoftLibrary.xaml',F+'Settings/Settings.json',T,Y+'config.yaml',Y+'launchpad-layout.json',L+'config.toml',L+'Install-LeopardWM.ps1',Y+'DesktopBridge.cs',Y+'Sync-Apps.ps1',D+'appearance/Manage-Appearance.ps1',D+'appearance/vscode.json','AppData/Roaming/Code/User/settings.json',F+'Settings/MultipleTopMostRecord.json',F+'Settings/Plugins/Flow.Launcher.Plugin.Program/Settings.json'}:
            (stage/k).parent.mkdir(parents=True,exist_ok=True)
            (stage/k).write_bytes(edits[k] if k in edits else (src/k).read_bytes())
        env=dict(os.environ,CHEZMOI_PROFILES='full,desktop',WINDOWS_DESKTOP_THEME='catppuccin',WINDOWS_DESKTOP_BAR='yasb',WINDOWS_DESKTOP_WM='Leopard')
        cfg=Path(temp)/'test.toml';cfg.write_text('')
        cmd=['chezmoi','--config',cfg,'--persistent-state',Path(temp)/'state.db','--cache',Path(temp)/'cache','--source',stage,'--destination',dest,'--no-tty']
        run(cmd+['apply','--exclude','externals,scripts'],env=env)
        for k in [T,Y+'config.yaml',Y+'launchpad-layout.json',L+'config.toml',F+'Settings/Settings.json',P+'LibraryPlugin.cs',F+'Themes/SoftLibrary.xaml',F+'Settings/MultipleTopMostRecord.json',P+'plugin.json',P+'library.png']:
            check((dest/k.replace('dot_config/','.config/')).read_bytes()==(stage/k).read_bytes(),'Restore mismatch: '+k)
        for name in ['creative_macropad.ahk','mydockfinder-hotkeys.ahk','zmk-text-replacements.ahk']:
            k='.config/autohotkey/'+name
            check(read(dest/k).strip()==read(H/k).strip(),'AHK drift: '+name)
        plan=json.loads(run(['powershell.exe','-NoProfile','-ExecutionPolicy','RemoteSigned','-File',stage/W/'install.ps1','-Profiles','full,desktop','-Bar','yasb','-Theme','catppuccin','-Plan']))
        check({'Flow-Launcher.Flow-Launcher','AmN.yasb','Microsoft.DotNet.SDK.10','AutoHotkey.AutoHotkey'}<=set(plan['Winget']),'Incomplete install plan')
        build(stage,Path(temp)/'compiled',Path(temp)/'testdock')
        subprocess.run(['powershell.exe','-NoProfile','-Command',"""$ErrorActionPreference='Stop';Get-ChildItem -Path $env:TEST_SRC -Recurse -Filter *.ps1 | ForEach-Object { $e=$null; $tokens=$null; [void][System.Management.Automation.Language.Parser]::ParseFile($_.FullName,[ref]$tokens,[ref]$e); if($e){throw $e[0]} }"""],env=dict(env,TEST_SRC=str(stage)),check=True)
        print('Fresh profile verified: 3 AHK + Win template,',len(cat),'catalog entries. Changes:',len(edits))
    for k in edits:print('  '+k)
    if not args.sync:return
    for k,old in original.items():
        p=src/k
        check((p.read_bytes() if p.exists() else None)==old,'Concurrent source change: '+k)
    done=[]
    try:
        for k,v in edits.items():
            p=src/k;p.parent.mkdir(exist_ok=True,parents=True)
            check((p.read_bytes() if p.exists() else None)==original[k],'Concurrent write: '+k)
            with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
                f.write(v)
            os.replace(f.name,p);done.append(k)
            check(p.read_bytes()==v,'Write mismatch: '+k)
    except BaseException:
        for k in reversed(done):
            p=src/k
            if p.read_bytes()!=edits[k]:continue
            if original[k] is None:p.unlink()
            else:p.write_bytes(original[k])
        raise
    print('OK: local chezmoi source updated. No live apply, commit or push.')
if __name__=='__main__':main()
