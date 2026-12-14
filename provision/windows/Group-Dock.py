"""HOMEPC / YASB 2.0.9. python Group-Dock.py [--check | --undo].
No downloads, no elevation. Operates only on the current user's desktop profile.
"""
import sys, os, shutil, subprocess, hashlib, marshal, types, zipfile, json
import tempfile, time, copy, re, base64, importlib.util, warnings
from pathlib import Path

HOME = Path.home()
LOCAL = HOME / 'AppData/Local'
BASE = Path(os.environ['ProgramFiles']) / 'YASB'
DEST = LOCAL / 'YASB-Grouped-2.0.9'
STATE = LOCAL / 'YASB' / 'grouped-dock-v1.json'
PIN = LOCAL / 'YASB' / 'taskbar_pinned.json'
LIVE = HOME / '.config'
SOURCE = HOME / '.local/share/chezmoi/dot_config'
THEME = Path('desktop-customization/yasb-catppuccin')
START = LIVE / THEME / 'Start-Yasb.ps1'
LIB = Path('lib/library.zip')
MODULE = 'core/widgets/services/taskbar/pin_manager.pyc'
EXPECTED = '155f81fe04abdd8418d4b8396eb331317719593c807dc404e59987feaac0dd48'
KEY = 'path:' + str(Path(os.environ['WINDIR']) / 'explorer.exe')
EXE = 'yasb.exe'
PS = str(Path(os.environ['WINDIR'])/'System32/WindowsPowerShell/v1.0/powershell.exe')
SELECTOR = r"""$groupedBar=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'YASB-Grouped-2.0.9\yasb.exe'
if((Test-Path -LiteralPath $groupedBar) -and (Test-Path -LiteralPath $yasb) -and (Get-Item -LiteralPath $yasb).VersionInfo.FileVersion -eq '2.0.9.0'){$yasb=$groupedBar}"""
def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)

def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None

def read(path):
    return path.read_bytes() if path.exists() else None

def atomic(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as fp:
        tmp = Path(fp.name)
        fp.write(data)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)

def _unique_id(context):
    # Same executable for filesystem folders, shell locations and Home.
    # Do not conflate third-party file managers with Windows Explorer.
    if (context.process_name or '').casefold() == 'explorer.exe' or (
        context.exe_path and os.path.basename(context.exe_path).casefold() == 'explorer.exe'
    ):
        return 'EXPLORER_PIN_ID'
    def original(context):
        pass
    return original(context)

def patch_module(data):
    require(data[:4] == importlib.util.MAGIC_NUMBER, 'Use Python 3.14 x64')
    old = []
    def rewrite(code):
        if code.co_qualname == 'PinManager._unique_id':
            require(not code.co_freevars and code.co_argcount == 1, 'Unexpected method')
            old.append(code)
            wrap = _unique_id.__code__
            return wrap.replace(co_qualname=code.co_qualname, co_filename='Group-Dock.py',
                co_consts=tuple(code if isinstance(x,types.CodeType) else
                                KEY if x=='EXPLORER_PIN_ID' else x for x in wrap.co_consts))
        return code.replace(co_consts=tuple(rewrite(c) if isinstance(c,types.CodeType) else c
                                           for c in code.co_consts))
    result = rewrite(marshal.loads(data[16:]))
    require(len(old)==1,'Unexpected PinManager layout')
    return data[:16]+marshal.dumps(result)

def build(folder):
    require(digest((BASE/LIB).read_bytes()) == EXPECTED, 'Installed YASB changed. Expected 2.0.9.')
    shutil.copytree(BASE,folder)
    warnings.filterwarnings("ignore",message="Duplicate name: 'core/widgets/services/quick_launch/providers/resources/__init__.pyc'",category=UserWarning)
    with zipfile.ZipFile(BASE/LIB) as src, zipfile.ZipFile(folder/LIB,'w') as out:
        for entry in src.infolist():
            data=src.read(entry)
            if entry.filename == MODULE:
                data=patch_module(data)
            out.writestr(copy.copy(entry),data)
    with zipfile.ZipFile(folder/LIB) as z, zipfile.ZipFile(BASE/LIB) as src:
        require(z.testzip() is None and z.namelist()==src.namelist(),'Invalid archive')
        require([e.filename for e in z.infolist() if e.CRC!=src.getinfo(e.filename).CRC]==[MODULE],
                'Expected exactly one changed module')
        def find(c):
            if c.co_qualname=='PinManager._unique_id':return c
            for x in c.co_consts:
                if isinstance(x,types.CodeType) and (found:=find(x)):return found
        fn=types.FunctionType(find(marshal.loads(z.read(MODULE)[16:])),{'os':os})
        for path in ('C:\\','D:\\Videos','shell:Downloads',None):
            ctx=types.SimpleNamespace(process_name='Explorer.EXE',exe_path=None,
                                      explorer_path=path,aumid='Folder' if path else None)
            require(fn(ctx)==KEY,'Explorer grouping failed')
        ctx=types.SimpleNamespace(process_name='foo.exe',exe_path=None,aumid='TestApp')
        require(fn(ctx)=='aumid:TestApp','App identity changed')

def text_edit(path, edit):
    raw=path.read_bytes()
    text=raw.decode('utf-8')
    nl='\r\n' if '\r\n' in text else '\n'
    return edit(text.replace('\r\n','\n')).replace('\n',nl).encode('utf-8')

GROUP_OPTIONS='      grouping:\n        enabled: true\n        show_count: false\n'

def config(text):
    import yaml
    before=yaml.safe_load(text)
    opts=before['widgets']['taskbar']['options']
    require('grouping' not in opts and opts['preview']['enabled'],'Taskbar already customized')
    require(text.count('      - dock_explorer\n')==1,'Unknown launcher layout')
    new=text
    section='  taskbar:\n    type: yasb.taskbar.TaskbarWidget\n    options:\n'
    require(new.count(section)==1,'Unexpected taskbar section')
    new=new.replace(section,section+GROUP_OPTIONS)
    opts['grouping']={'enabled':True,'show_count':False}
    require(before==yaml.safe_load(new),'Unexpected YAML difference')
    return new

def separate_launcher(text):
    import yaml
    data=yaml.safe_load(text)
    widgets=data['widgets']
    center=data['bars']['catppuccin-dock']['widgets']['center']
    opts=widgets['dock_explorer']['options']
    require(opts['class_name']=='quick-launch-widget' and
            opts['callbacks']['on_left']=='exec explorer.exe','Explorer shortcut changed')
    require(widgets['taskbar']['options']['grouping']['enabled'],'Grouping disabled')
    if 'dock_explorer' in center:
        require(center.count('dock_explorer')==1 and
                center.index('dock_explorer')==center.index('dock_library')+1,
                'Custom launcher order, left unchanged')
        return text
    key='      - dock_library\n'
    require(text.count(key)==1 and center.count('dock_library')==1,'Unknown dock layout')
    center.insert(center.index('dock_library')+1,'dock_explorer')
    updated=text.replace(key,key+'      - dock_explorer\n')
    require(yaml.safe_load(updated)==data,'Unexpected launcher diff')
    return updated

def restore_launcher(check=False):
    # Grouping v1 removed the existing shortcut and added one synthetic pin.
    # Preserve subsequent edits, including unrelated widgets in the same YAML.
    sys.path.append(str(BASE/LIB))
    original=STATE.read_bytes()
    record=json.loads(original)
    live=LIVE/'yasb/config.yaml'
    changes={}
    for path,fn in files():
        if fn is not config:continue
        current=path.read_bytes()
        updated=text_edit(path,separate_launcher)
        if updated==current:continue
        nl=b'\r\n' if b'\r\n' in current else b'\n'
        group=GROUP_OPTIONS.encode().replace(b'\n',nl)
        require(updated.count(group)==1,'Unexpected grouping options: '+str(path))
        baseline=updated.replace(group,b'',1)
        require(config(baseline.decode().replace('\r\n','\n'))==updated.decode().replace('\r\n','\n'),
                'Cannot preserve current profile for undo')
        changes[path]=(current,updated)
        record[str(path)]=[base64.b64encode(baseline).decode(),digest(updated)]
    if not changes:
        print('Explorer shortcut already present beside the app grid.')
        return
    # Only undo the exact pin created by this installer. Never edit custom pins.
    saved,expected=record.get(str(PIN),(None,None))
    current=read(PIN)
    if current and digest(current)==expected:
        before=base64.b64decode(saved) if saved is not None else None
        if json.loads(current)==json.loads(pins(before)):
            changes[PIN]=(current,before)
            record[str(PIN)]=[saved,digest(before)]
    if check:
        print('PASS: grid -> grey Explorer shortcut -> grouped windows, pending files:',len(changes))
        return
    # Publish live YAML last, once pin state and the theme sources are ready.
    if live in changes:changes[live]=changes.pop(live)
    changes[STATE]=(original,json.dumps(record).encode())
    written=[]
    try:
        for path,(old,new) in changes.items():
            require(read(path)==old,'Concurrent edit: '+str(path))
            atomic(path,new)
            written.append(path)
            require(read(path)==new,'Write failed: '+str(path))
        if live in changes:os.utime(live,None)
    except BaseException:
        for path in reversed(written):
            old,new=changes[path]
            if read(path)==new:atomic(path,old)
        if live in written:os.utime(live,None)
        raise
    print('OK: grey Explorer shortcut restored, running windows grouped separately.')

def launcher(text):
    marker=r"$yasb=Join-Path $env:ProgramFiles 'YASB\yasb.exe'"
    require(text.count(marker)==1 and '$groupedBar' not in text,'Unexpected launcher')
    return text.replace(marker,marker+'\n'+SELECTOR)

OLD_HEADER = '.taskbar-preview .header { background-color: transparent; }'
COMFORT_HEADER = """.taskbar-preview .header { background-color: transparent; padding-bottom: 4px; }
.taskbar-preview .header .title { color: #eef1f5; font-size: 13px; }
.taskbar-preview .close-button {
    font-family: "Segoe Fluent Icons", "Segoe MDL2 Assets";
    font-weight: 400;
    font-size: 12px;
    min-width: 36px;
    max-width: 36px;
    min-height: 32px;
    max-height: 32px;
    border-radius: 5px;
    background-color: rgba(255, 255, 255, 18);
    color: #f3f5fa;
}
.taskbar-preview .close-button:hover { background-color: #c42b38; color: #ffffff; }"""

def style(text):
    # YASB positions the preview cells itself. Avoid padding on the popup.
    text,n=re.subn(r'(?m)^\.taskbar-preview, \.taskbar-preview \.header \{[^\n]*\}$',
        '.taskbar-preview { background-color: rgba(32, 34, 39, 242); border-radius: 12px; }\n'
        '.taskbar-preview .preview-item { border-radius: 8px; }\n'
        '.taskbar-preview .preview-item:hover { background-color: #4b515c; }\n'
        + COMFORT_HEADER,text)
    require(n==1,'Unexpected preview CSS')
    return text

def refresh_headers(check=False):
    # Keep the original pre-grouping rollback data, updating only CSS hashes.
    original=STATE.read_bytes()
    record=json.loads(original)
    changes={}
    live_css=LIVE/'yasb/styles.css'
    for path,fn in files():
        if fn is not style:continue
        current=path.read_bytes()
        saved,expected=record[str(path)]
        require(digest(current)==expected,'CSS changed separately, left untouched: '+str(path))
        desired=style(base64.b64decode(saved).decode('utf-8').replace('\r\n','\n'))
        if b'\r\n' in current:desired=desired.replace('\n','\r\n')
        new=desired.encode('utf-8')
        if new==current:continue
        updated=text_edit(path,lambda s:s.replace(OLD_HEADER,COMFORT_HEADER))
        require(new==updated,'Unexpected CSS difference: '+str(path))
        changes[path]=(current,new)
        record[str(path)][1]=digest(new)
    if check:
        print('PASS: verified dock CSS, pending updates:',len(changes))
        return
    if not changes:
        print('Preview headers are up to date.')
        return
    changes[STATE]=(original,json.dumps(record).encode())
    written=[]
    try:
        for path,(old,new) in changes.items():
            require(read(path)==old,'Concurrent edit: '+str(path))
            atomic(path,new)
            written.append(path)
            require(read(path)==new,'Write failed: '+str(path))
        # YASB 2.0.9 listens to modified events, not atomic rename events.
        if live_css in changes:os.utime(live_css,None)
    except BaseException:
        for path in reversed(written):
            old,new=changes[path]
            if read(path)==new:atomic(path,old)
        if live_css in written:os.utime(live_css,None)
        raise
    print('OK: 36px preview headers, 36x32 close buttons. Reopen the preview.')

def files():
    yield LIVE/'yasb/config.yaml',config
    yield LIVE/'yasb/styles.css',style
    for root in [SOURCE,LIVE]:
        for name,fn in [('config.yaml',config),('styles.css',style),
                        ('Start-Yasb.ps1',launcher),('Manage.ps1',launcher)]:
            yield root/THEME/name,fn
        yield root/'desktop-customization/leopardwm-test/Use-WindowManager.ps1',launcher

def pins(data):
    state=json.loads(data or b'{}')
    apps=state.setdefault('pinned_apps',{})
    order=state.setdefault('pinned_order',[])
    require(not any(k.lower().startswith('explorer:') or k.lower()==KEY.lower()
                    for k in list(apps)+order),'Review existing Explorer pins first')
    apps[KEY]={'title':'Проводник'}
    order.insert(0,KEY)
    return json.dumps(state,indent=2,ensure_ascii=False).encode()

def plan():
    require(sys.version_info[:2]==(3,14),'Python 3.14 required')
    require(digest((BASE/LIB).read_bytes())==EXPECTED,'YASB 2.0.9 archive mismatch')
    sys.path.append(str(BASE/LIB))
    changes={}
    for path,fn in files():
        data=path.read_bytes()
        updated=text_edit(path,fn)
        require(path.read_bytes()==data,'Concurrent edit: '+str(path))
        changes[path]=(data,updated)
    return changes

def ps(code):
    result=subprocess.run([PS,'-NoProfile','-NonInteractive','-Command',
        "$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);"+code],
        capture_output=True,timeout=20)
    if result.returncode:
        detail=(result.stderr or result.stdout).decode('utf-8-sig',errors='replace').strip()
        raise RuntimeError(f'PowerShell exit {result.returncode}: {detail}')
    return result.stdout.decode('utf-8-sig').strip()

PROCESS_QUERY=r"""
$session=[Diagnostics.Process]::GetCurrentProcess().SessionId
for($n=0;$n -lt 40;$n++){
    $paths=@()
    $retry=$false
    foreach($proc in [Diagnostics.Process]::GetProcessesByName('yasb')){
        try{
            if($proc.SessionId -ne $session -or $proc.HasExited){continue}
            $path=$proc.MainModule.FileName
            if(!$path){$retry=$true;continue}
            $paths+=$path
        }catch{
            # The process can exit while its main module is being unloaded.
            $retry=$true
        }finally{$proc.Dispose()}
    }
    if(!$retry){$paths;exit 0}
    Start-Sleep -Milliseconds 100
}
throw 'Could not identify the YASB process for 4 seconds. No unknown process was stopped.'
"""

def running():
    raw=ps(PROCESS_QUERY)
    current={Path(path) for path in raw.splitlines() if path}
    require(current <= {BASE/EXE,DEST/EXE}, 'Unknown YASB instance, left untouched')
    return current

def stop():
    if running():
        # Wait on the original process handles. Never require a readable
        # executable path from a process that is already shutting down.
        ps(r"""
$session=[Diagnostics.Process]::GetCurrentProcess().SessionId
$stock=Join-Path $env:ProgramFiles 'YASB\yasb.exe'
$custom=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'YASB-Grouped-2.0.9\yasb.exe'
$targets=@([Diagnostics.Process]::GetProcessesByName('yasb') | Where-Object {$_.SessionId -eq $session})
foreach($target in $targets){
    if($target.HasExited){continue}
    if($target.MainModule.FileName -notin @($stock,$custom)){throw 'Unverified YASB process'}
    $null=$target.Handle
}
if($targets.Count){
    & (Join-Path $env:ProgramFiles 'YASB\yasbc.exe') stop | Out-Null
    foreach($target in $targets){
        if(!$target.WaitForExit(10000)){throw 'Timed out waiting for YASB to exit'}
    }
}
exit 0
""")
        if not running():return
        raise RuntimeError('YASB did not exit. Close it from the tray and retry.')

def launch(check=False):
    args=[PS,'-NoProfile','-ExecutionPolicy','Bypass','-File',str(START)]
    subprocess.run(args+(['-CheckOnly'] if check else []),check=True,timeout=20)

def verify(expected):
    for _ in range(10):
        time.sleep(.7)
        if expected in running():
            time.sleep(3)
            require(expected in running(),'YASB exited early')
            return
    raise RuntimeError('YASB did not start')

def save_state(changes):
    state={str(path):[base64.b64encode(old).decode() if old is not None else None,
                      digest(new)] for path,(old,new) in changes.items()}
    atomic(STATE,json.dumps(state).encode())

def undo_plan():
    state=json.loads(STATE.read_bytes())
    changes={}
    for path in [p for p,fn in files()]+([PIN] if str(PIN) in state else []):
        encoded,expected=state[str(path)]
        if path==PIN and expected==digest(base64.b64decode(encoded) if encoded else None):
            continue
        old=base64.b64decode(encoded) if encoded is not None else None
        current=read(path)
        if current==old:continue
        if digest(current)!=expected:
            if path==PIN and current:
                d=json.loads(current)
                d.get('pinned_apps',{}).pop(KEY,None)
                d['pinned_order']=[k for k in d.get('pinned_order',[]) if k!=KEY]
                old=json.dumps(d,ensure_ascii=False,indent=2).encode()
            else:
                raise RuntimeError('File has newer edits, not overwriting: '+str(path))
        changes[path]=(current,old)
    return changes

def apply(changes,undo=False):
    launch(check=True)
    saved=[]
    state_written=False
    try:
        stop()
        if not undo:
            save_state(changes)
            state_written=True
        for path,(old,new) in changes.items():
            require(read(path)==old,'Concurrent edit: '+str(path))
            atomic(path,new)
            saved.append(path)
            require(read(path)==new,'Write failed: '+str(path))
        launch()
        verify((BASE if undo else DEST)/EXE)
    except BaseException:
        print('Restoring previous files...')
        if saved and len(saved)==len(changes):stop()
        for path in reversed(saved):
            old,new=changes[path]
            require(read(path)==new,'Preserving newer changes: '+str(path))
            atomic(path,old)
        if state_written:STATE.unlink(missing_ok=True)
        # A prior interrupted attempt may have left the desktop without a bar.
        if not running():launch()
        raise
    if undo:STATE.unlink()

def main():
    args=sys.argv[1:]
    require(args in ([],['--undo'],['--check']),'Use --check, --undo, or no options')
    if args!=['--check']:
        require(Path(os.environ['LOCALAPPDATA'])==LOCAL,'Run from your normal Windows PowerShell session')
    if args==['--undo']:
        require(STATE.is_file(),'No saved installation')
        apply(undo_plan(),True)
        print('Original dock restored. Inactive copy kept at',DEST)
        return
    if STATE.exists():
        restore_launcher(check=args==['--check'])
        refresh_headers(check=args==['--check'])
        return
    changes=plan()
    with tempfile.TemporaryDirectory(prefix='yasb-dock-') as tmp:
        stage=Path(tmp)/'build'
        build(stage)
        if args==['--check']:
            print('PASS: profile, YAML, archive, Explorer grouping, original app identity.')
            return
        require(ps(r"(Get-Item -LiteralPath (Join-Path $env:ProgramFiles 'YASB\yasb.exe')).VersionInfo.FileVersion")=='2.0.9.0','Unexpected YASB version')
        if DEST.exists():
            require(not DEST.is_symlink() and not DEST.is_junction(),'Unexpected directory link')
            def inventory(root):
                return {p.relative_to(root):digest(p.read_bytes()) for p in root.rglob('*') if p.is_file()}
            require(inventory(stage)==inventory(DEST),'Existing user copy differs. Left untouched: '+str(DEST))
        else:
            shutil.move(str(stage),str(DEST))
    apply(changes)
    print('OK: grouped dock running. Hover over Explorer to see the windows.')
    print('Undo: python "'+str(Path(__file__).resolve())+'" --undo')

if __name__=='__main__':
    main()

