import json, os, re, subprocess, sys, time, urllib.request, webbrowser
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

root = Path.home()/'WorkingFolder'/'UpdateCenter'
settings = root/'UniGetUI'/'Settings'
cache = root/'Reports'/'releases.json'
repos = {'LeopardWM':'jcardama/LeopardWM','YASB':'amnweb/yasb',
         'UniGetUI':'Devolutions/UniGetUI','Vial portable':'vial-kb/vial-gui'}
def read(p):
    try: return json.loads(p.read_text(encoding='utf-8-sig'))
    except (ValueError,OSError): return {}
def exclusions():
    return set(read(root/'github-options.json').get('excluded',[])) & repos.keys()

def save_exclusion(key, excluded):
    keys=exclusions()
    if excluded: keys.add(key)
    else: keys.discard(key)
    path=root/'github-options.json'
    tmp=path.with_suffix(f'.{os.getpid()}.tmp')
    tmp.write_text(json.dumps({'excluded':sorted(keys)}),encoding='utf8')
    tmp.replace(path)

def latest(name):
    try:
        req=urllib.request.Request('https://api.github.com/repos/'+repos[name]+'/releases/latest',headers={'User-Agent':'HomePC-release-monitor'})
        with urllib.request.urlopen(req,timeout=12) as response:
            return json.load(response)['tag_name'].lstrip('vV')
    except Exception: return None

def refresh():
    import msvcrt
    cache.parent.mkdir(parents=True,exist_ok=True)
    with cache.with_suffix('.lock').open('a+b') as f:
        f.seek(0)
        try: msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError: return
        if time.time()-read(cache).get('checked',0)<86400: return
        active=sorted(repos.keys()-exclusions())
        with ThreadPoolExecutor(4) as pool:
            d=dict(zip(active,pool.map(latest,active)))
        temp=cache.with_suffix('.tmp')
        temp.write_text(json.dumps(dict(checked=time.time(),versions=d)),encoding='utf8')
        temp.replace(cache)

def rels():
    current=read(root/'Reports'/'versions.json')
    current['LeopardWM']=read(Path.home()/'.config/desktop-customization/leopardwm-test/runtime/release.json').get('version')
    newest=read(cache).get('versions',{})
    for key in repos:
        a,b=current.get(key),newest.get(key)
        def v(s): return tuple(map(int,s.split('.'))) if s and re.fullmatch(r'\d+(\.\d+){1,3}',s) else ()
        state='?' if not v(a) or not v(b) else ('↑' if v(a)<v(b) else '=')
        yield state, key, f"{key}  {a or '?'}  →  {b or '?'}"

def native_mode():
    return (root/'native.enabled').exists()

def sync_native():
    import native
    try:
        native.sync()
        return True
    except Exception as error:
        (root/'Reports/native-error.txt').write_text(str(error),encoding='utf8')
        return False

def report():
    from datetime import datetime
    def fresh(s):
        try: return 0 <= time.time()-datetime.fromisoformat(s).timestamp() < 90000
        except (TypeError, ValueError): return False
    counts={}
    health=read(settings/'ManagerHealth.json')
    for name in ['Winget','Scoop','MicrosoftStore']:
        u=health.get(name,{}).get('Updates',{})
        stamp=u.get('LastSuccessUtc')
        if fresh(stamp) and max(u.get('LastFailureUtc') or '',u.get('LastIncompleteUtc') or '')<stamp and isinstance(u.get('LastPackageCount'),int):
            counts[name]=u['LastPackageCount']
    drivers=read(settings/'CachedMetadata/drivers.json')
    updates=drivers.get('Updates',drivers.get('updates'))
    if isinstance(updates,list) and fresh(drivers.get("CheckedAt",drivers.get("checkedAt"))): counts['Drivers']=len(updates)
    connected=native_mode()
    ok=sync_native() if connected else True
    hidden=exclusions()
    rows=[] if connected else [row for row in rels() if row[1] not in hidden]
    names=['Winget','Scoop','MicrosoftStore','Drivers']
    # ManagerHealth has aggregate counts before package exclusions.
    rules=read(settings/'Configuration/IgnoredPackageUpdates.json')
    filtered={key.split(chr(92),1)[0].lower() for key in rules}
    withheld={k for k in names if k.lower() in filtered and counts.get(k)}
    for k in withheld: counts.pop(k)
    total=sum(counts.values())+sum(s=='↑' for s,k,t in rows)
    unknown=len(counts)<4 or any(s=='?' for s,k,t in rows)
    tip=['Последний результат по источникам']+[k+'   '+('список в UniGetUI' if k in withheld else str(counts.get(k,'?'))) for k in names]+[s+' '+t for s,k,t in rows]+['? Неполные данные · ПКМ — релизы']
    if connected:
        tip[-1]='UniGetUI · homepc-' if ok else 'Ошибка каталога · Reports/native-error.txt'
        unknown=unknown or not ok
        for key,info in read(root/'Reports/release-status.json').items():
            if info.get('state')=='waiting':
                from datetime import timezone,timedelta
                date=datetime.fromisoformat(info['eligible']).astimezone(timezone(timedelta(hours=3)))
                tip.append(f"{key} {info['version']} · выдержка до {date:%d.%m %H:%M} МСК")
            if info.get('state')=='blocked':
                tip.append(f"{key} · проверка не пройдена, см. release-status.json")
                unknown=True
    return {'label':'↧ '+(str(total) if total else '')+('?' if unknown else ''),'tooltip':'\n'.join(tip)}

def show():
    if native_mode():
        os.startfile(str(root/'UniGetUI/UniGetUI.exe'))
        return
    import tkinter as tk
    t=tk.Tk()
    t.title('Релизы GitHub · ручная установка')
    t.configure(bg='#1e1e2e',padx=20,pady=18)
    switches={}
    for i,(s,k,title) in enumerate(rels()):
        tk.Label(t,text=s+'  '+title,font=('Segoe UI',11),fg='#a6e3a1' if s=='↑' else '#cdd6f4',bg='#1e1e2e').grid(row=i,column=0,sticky='w',pady=8)
        tk.Button(t,text='Релиз ↗',command=lambda key=k:webbrowser.open('https://github.com/'+repos[key]+'/releases/latest')).grid(row=i,column=1,padx=12)
        switches[k]=tk.BooleanVar(value=k not in exclusions())
        tk.Checkbutton(t,text='Отслеживать',variable=switches[k],command=lambda key=k:save_exclusion(key,not switches[key].get()),bg='#1e1e2e',selectcolor='#313244',fg='#cdd6f4').grid(row=i,column=2,sticky='w')
    tk.Label(t,text='Настройки GitHub сохраняются сразу. Панель обновится в течение 10 минут.',fg='#cdd6f4',bg='#1e1e2e').grid(row=5,columnspan=3,pady=10)
    tk.Label(t,text='Для YASB и LeopardWM сначала проверь совместимость со скриптами запуска.',fg='#f9e2af',bg='#1e1e2e').grid(row=6,columnspan=3)
    t.mainloop()

if __name__=='__main__':
    if 'refresh' in sys.argv: refresh()
    elif 'show' in sys.argv: show()
    elif native_mode() and (root/'idle_updates.py').exists():
        # The old YASB config can remain loaded until the scheduler is connected.
        print(json.dumps({'label':'','tooltip':''}),flush=True)
        if not (root/'idle.enabled').exists():
            import idle_updates
            if not idle_updates.busy(): sync_native()
    else:
        if not native_mode() and time.time()-read(cache).get('checked',0)>=86400:
            subprocess.Popen([sys.executable,__file__,'refresh'],creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        sys.stdout.reconfigure(encoding='utf8')
        print(json.dumps(report(),ensure_ascii=False))
