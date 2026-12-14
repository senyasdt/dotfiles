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

def prepare(source,folder):
    BASE=source
    require((BASE/LIB).is_file(), 'Missing YASB library')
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
