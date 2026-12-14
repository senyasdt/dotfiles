"""One local eligibility check. No polling agent, no network until eligibility."""
import ctypes as c
from ctypes import wintypes as w
from datetime import datetime
import json,os,subprocess,sys,time,winreg
from pathlib import Path
import native

root=native.root
ui=root/'UniGetUI'
exe=ui/'UniGetUI.exe'
settings=ui/'Settings'
reports=root/'Reports'
state=reports/'idle-check.json'
marker=reports/'last-idle-start.json'
day=86400

def read(p):
    return native.read(p) if p.exists() else {}

def recent():
    t=read(marker).get('timestamp',0)
    health=read(settings/'ManagerHealth.json')
    for key in ('Winget','Scoop','MicrosoftStore'):
        stamp=health.get(key,{}).get('Updates',{}).get('LastSuccessUtc')
        if stamp:t=max(t,datetime.fromisoformat(stamp).timestamp())
    return t

def reason(seconds,notification,steam,fullscreen):
    if seconds<900:return 'active-input'
    if steam:return 'steam-game'
    if fullscreen or notification in (2,3,4,7):return 'game-or-presentation'
    if notification not in (1,5,6):return 'unknown-session'
    return ''

def busy():
    class Last(c.Structure):
        _fields_=[('cbSize',w.UINT),('dwTime',w.DWORD)]
    info=Last(c.sizeof(Last),0)
    if not c.windll.user32.GetLastInputInfo(c.byref(info)):return 'no-session'
    seconds=((c.windll.kernel32.GetTickCount()-info.dwTime)&0xffffffff)/1000
    if seconds<900:return 'active-input'
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam') as key:
            steam=winreg.QueryValueEx(key,'RunningAppID')[0]
    except FileNotFoundError:steam=0
    n=c.c_int()
    if c.windll.shell32.SHQueryUserNotificationState(c.byref(n))!=0:return 'unknown-session'
    u=c.windll.user32
    u.GetForegroundWindow.restype=w.HWND
    hwnd=u.GetForegroundWindow()
    full=False
    if hwnd:
        class Monitor(c.Structure):
            _fields_=[('size',w.DWORD),('screen',w.RECT),('work',w.RECT),('flags',w.DWORD)]
        u.MonitorFromWindow.restype=w.HANDLE
        mon=Monitor();mon.size=c.sizeof(mon)
        rect=w.RECT();name=c.create_unicode_buffer(256)
        h=w.HWND(hwnd)
        u.GetClassNameW(h,name,256)
        if name.value not in ('Progman','WorkerW','Shell_TrayWnd'):
            screen=u.MonitorFromWindow(h,2)
            if not screen or not u.GetMonitorInfoW(w.HANDLE(screen),c.byref(mon)) or not u.GetWindowRect(h,c.byref(rect)):
                return 'unknown-display'
            r=mon.screen
            full=rect.left<=r.left and rect.top<=r.top and rect.right>=r.right and rect.bottom>=r.bottom
    return reason(seconds,n.value,steam,full)

def hidden(args):
    return subprocess.check_output(args,creationflags=subprocess.CREATE_NO_WINDOW,
                                   timeout=15,stderr=subprocess.DEVNULL,text=True,encoding='utf8').strip()
def running():
    return hidden(['pwsh.exe','-NoProfile','-NonInteractive','-Command',
        "Get-Process UniGetUI -ErrorAction SilentlyContinue | Where-Object SessionId -eq (Get-Process -Id $PID).SessionId | ForEach-Object {if(!$_.Path){'unknown'}else{$_.Path}};exit 0"]).splitlines()
def ipc(*args):
    x=json.loads(hidden([str(ui/'uniget.exe'),*args]))
    if x.get('status')!='success':raise RuntimeError('UniGetUI unavailable')
    return x
def safe_tray():
    a=ipc('app','status')['app']
    if not (a.get('windowVisible') is False and a.get('windowAvailable') and a.get('canQuit')):return False
    return all(op.get('canForget') is True and op.get('canCancel') is False
               for op in ipc('operation','list')['operations'])
def run():
    if time.time()-recent()<day:return 'not-due'
    skip=busy()
    if skip:return skip
    cfg=settings/'Configuration'
    if not (cfg/'DisableAutoCheckforUpdates').exists() or (cfg/'AutomaticallyUpdatePackages').exists():
        return 'review-settings'
    processes=running()
    if processes and ([Path(p) for p in processes]!=[exe] or not safe_tray()):return 'app-busy'
    if busy():return 'activity-resumed'
    native.sync()
    if busy():return 'activity-resumed'
    if processes:
        if not safe_tray() or busy():return 'app-busy'
        ipc('app','quit')
        for _ in range(8):
            time.sleep(1)
            if not running():break
        else:return 'still-running'
    if busy() or running():return 'deferred'
    env=dict(os.environ,PSModulePath=r'C:\Program Files\WindowsPowerShell\Modules;C:\Windows\System32\WindowsPowerShell\v1.0\Modules')
    subprocess.Popen([str(exe),'--daemon'],cwd=ui,env=env,creationflags=subprocess.CREATE_NO_WINDOW,
                     stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    native.save(marker,dict(timestamp=time.time()))
    return 'started'
if __name__=='__main__':
    try:
        result=run()
        # Keep a separate heartbeat so a skipped check never erases an error.
        native.save(reports/'idle-heartbeat.json',dict(timestamp=time.time(),result=result))
        if result!='not-due':native.save(state,dict(timestamp=time.time(),result=result))
    except Exception as e:
        native.save(state,dict(timestamp=time.time(),result='error',detail=str(e)[:220]))
        raise
