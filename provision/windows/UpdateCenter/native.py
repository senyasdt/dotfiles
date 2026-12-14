"""HomePC Scoop bucket. Import version, URL and SHA-256 only, never external hooks."""
import json,os,sys,re,hashlib,shutil,tempfile,subprocess,uuid,ctypes
import release_guard as guard
from pathlib import Path

home=Path.home()
root=home/'WorkingFolder/UpdateCenter'
desktop=home/'.config/desktop-customization'
wm=desktop/'leopardwm-test'
rt=wm/'runtime'
local=home/'AppData/Local'
group=local/'YASB-Grouped-2.0.9'
vial=local/'Programs/Vial-0.7.5-portable/Vial'
scoop=Path(os.environ.get('SCOOP') or home/'scoop')
bucket=scoop/'buckets/homepc-updates/bucket'
spec={
 'yasb':('amnweb/yasb','yasb-{}-x64.msi','MIT'),
 'leopardwm':('jcardama/LeopardWM','LeopardWM-{}-x86_64-windows.zip','GPL-3.0-only'),
 'vial':('vial-kb/vial-gui','Vial-v{}-portable.zip','GPL-2.0-only')}
def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def read(p):return json.loads(p.read_text('utf-8-sig'))
def save(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_name(p.name+'.'+uuid.uuid4().hex+'.tmp')
    t.write_text(json.dumps(data,indent=2),encoding='utf8')
    t.replace(p)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def version(v):
    need(isinstance(v,str) and re.fullmatch(r'\d+\.\d+\.\d+',v),'Unexpected release version')
    return tuple(map(int,v.split('.')))
def ps(cmd):
    return subprocess.run(['pwsh.exe','-NoProfile','-NonInteractive','-Command',"$ErrorActionPreference='Stop';"+cmd],check=True,timeout=90,stdout=subprocess.PIPE).stdout.decode('utf8','replace').strip()
def product(p):
    return ps("(Get-Item -LiteralPath '"+str(p).replace("'","''")+"').VersionInfo.ProductVersion").split('+')[0]
def installed(k):
    if k=='leopardwm':
        m=read(rt/'release.json')
        for n in ['leopardwm.exe','leopardwm-cli.exe','lwm.exe','leopardwm-watchdog.exe']:
            need(sha(rt/m['directory']/n)==m['hashes'][n].lower(),'Changed local LeopardWM binary: '+n)
        return m['version']
    if k=='yasb':return product(group/'yasb.exe')
    rec=root/'Reports/vial-active.json'
    info=read(rec) if rec.exists() else dict(version='0.7.5',hash='a5c595c6404bef95eaae141b6ef7bd99d4367558319ed6e2365ac790092a5d86')
    need(sha(vial/'Vial.exe')==info['hash'],'Unknown Vial portable build')
    return info['version']
def manifest(k,x):
    repo,pattern,license=spec[k]
    v=x['version'];version(v)
    asset=x.get('architecture',{}).get('64bit',x)
    url=f'https://github.com/{repo}/releases/download/v{v}/'+pattern.format(v)
    h=asset['hash'].lower()
    need(asset['url']==url and re.fullmatch('[0-9a-f]{64}',h),'Unrecognized asset '+k)
    hook=("& '"+sys.executable.replace("'","''")+"' -B '"+str(root/'native.py').replace("'","''")+
          "' apply "+k+" "+v+" $dir "+h+"; if ($LASTEXITCODE -ne 0) { throw 'HomePC activation failed' }")
    return dict(version=v,homepage='https://github.com/'+repo,license=license,
        description='HomePC / '+k+' managed desktop installation',url=url+'#/payload.bin',hash=h,installer=dict(script=hook))
def sync(initial=False):
    for k in spec:
        p=bucket/('homepc-'+k+'.json')
        if not initial and not p.exists():continue
        x=manifest(k,read(scoop/f'buckets/extras/bucket/{k}.json'))
        if initial:
            actual=installed(k)
            if version(actual)!=version(x['version']):
                x=manifest(k,read(root/'baseline'/f'{k}.json'))
                need(actual==x['version'],'Unknown local version: '+k)
        if not initial:
            receipt=scoop/'apps'/('homepc-'+k)/'current'/'scoop-manifest.json'
            current=read(receipt) if receipt.exists() else {}
            already=current.get('version')==x['version'] and current.get('hash')==x['hash']
            if not guard.check(k,x,current=already):continue
        if p.exists():
            old=read(p)
            if version(old['version'])>version(x['version']) or x==old:continue
            need(old['homepage']==x['homepage'],'Unexpected existing package')
        save(p,x)
def swap(dest,stage,stop,start):
    backup=dest.with_name(dest.name+'.before-'+uuid.uuid4().hex[:8])
    stop()
    try:
        dest.rename(backup)
        try:
            stage.rename(dest)
            start()
        except Exception:
            if dest.exists():
                stop()
                dest.rename(stage)
            backup.rename(dest)
            raise
    except Exception:
        start()
        raise
    print('Previous files:',backup)
def activate_yasb(src,v):
    import grouped
    need(product(src/'yasb.exe')==v,'YASB version mismatch')
    need(product(Path(os.environ['ProgramFiles'])/'YASB/yasb.exe')=='2.0.9','Desktop launcher changed')
    for path in [wm/'Use-WindowManager.ps1',desktop/'yasb-catppuccin/Start-Yasb.ps1']:
        need(group.name in path.read_text('utf-8-sig'),'YASB selection changed')
    stage=group.with_name('YASB-stage-'+uuid.uuid4().hex[:8])
    grouped.prepare(src,stage)
    need(group/'yasb.exe' in grouped.running(),'Grouped YASB must be running')
    grouped.launch(True)
    def start():
        grouped.launch();grouped.verify(group/'yasb.exe')
    swap(group,stage,grouped.stop,start)
def activate_wm(src,v,h):
    p=rt/'release.json'
    old=read(p)
    need(read(rt/'selection.json')['enabled'],'Select LeopardWM before updating')
    live=home/'AppData/Roaming/leopardwm/config/config.toml'
    original=live.read_bytes()
    def query(path):
        return subprocess.check_output([str(path/'lwm.exe'),'query','hotkeys'],timeout=8).splitlines()
    previous=rt/old['directory']
    bindings=set(query(previous))
    need(bindings,'Cannot verify active hotkeys')
    d=f'LeopardWM-{v}-x86_64-windows'
    target=rt/d
    need(not target.exists(),'Release directory already exists; inspect before retry')
    hashes={f:sha(src/f).upper() for f in old['hashes']}
    shutil.copytree(src,target)
    need(all(sha(target/f)==hh.lower() for f,hh in hashes.items()),'Staging failed')
    new=dict(old,version=v,directory=d,archiveSha256=h,url=read(bucket/'homepc-leopardwm.json')['url'].split('#')[0],hashes=hashes)
    def control(op):
        subprocess.run(['pwsh.exe','-NoProfile','-NonInteractive','-File',str(wm/'Use-WindowManager.ps1'),'-Operation',op],check=True,timeout=100)
    def start(path):
        cli=str(path/'lwm.exe')
        subprocess.run([cli,'run','--no-watchdog','--wait-ms','8000'],cwd=path,
                       stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                       check=True,timeout=15)
        subprocess.run([cli,'status'],check=True,timeout=8)
        need(bindings.issubset(set(query(path))),'Hotkeys changed')
        need(live.read_bytes()==original,'Config changed during startup')
    save(rt/('before-'+old['version']+'.json'),old)
    (rt/('before-'+old['version']+'.toml')).write_bytes(original)
    need(live.read_bytes()==original,'Concurrent config edit')
    control('Stop')
    try:
        save(p,new);start(target)
    except Exception:
        try:control('Stop')
        finally:
            save(p,old)
            if live.read_bytes()!=original:
                live.replace(rt/('failed-'+uuid.uuid4().hex+'.toml'))
                live.write_bytes(original)
            start(previous)
        raise
def apply(k,v,folder,h):
    need(not ctypes.windll.shell32.IsUserAnAdmin(),'Run as the normal desktop user')
    p=read(bucket/f'homepc-{k}.json')
    need((p['version'],p['hash'])==(v,h),'Bucket changed during installation')
    need(folder.resolve()==(scoop/'apps'/('homepc-'+k)/v).resolve(),'Unexpected package directory')
    payload=folder/'payload.bin'
    need(sha(payload)==h,'Payload checksum mismatch')
    old=installed(k)
    if v==old:
        print('Verified existing installation:',k,v);return
    need(version(v)>version(old),'Refusing downgrade')
    trusted=manifest(k,read(scoop/f'buckets/extras/bucket/{k}.json'))
    need(all(p.get(field)==trusted[field] for field in ('url','version','homepage','hash')),'Package does not match Extras')
    need(guard.check(k,trusted,force=True),'Release still in waiting period')
    guard.audit(k,trusted,payload)
    need(sha(payload)==h,'File changed after scan')
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        stage=Path(temp)
        if k=='yasb':
            msi=stage/'yasb.msi'
            shutil.copyfile(payload,msi)
            out=stage/'files'
            out.mkdir()
            subprocess.run([str(Path(os.environ['SystemRoot'])/'System32/msiexec.exe'),'/a',str(msi),'/qn','/norestart','TARGETDIR='+str(out)],check=True,timeout=120)
        else:
            shutil.unpack_archive(payload,stage,'zip')
        if k=='yasb':guard.scan(out)
        activate(k,v,h,stage)
    guard.mark_installed(k,v,h)
def activate(k,v,h,folder):
    exe={'yasb':'yasb.exe','leopardwm':'leopardwm.exe','vial':'Vial.exe'}[k]
    matches=list(folder.rglob(exe))
    need(len(matches)==1,'Unknown package layout')
    src=matches[0].parent
    if k=='yasb':activate_yasb(src,v)
    elif k=='leopardwm':activate_wm(src,v,h)
    else:
        need(not ps("Get-Process Vial -ErrorAction SilentlyContinue | ForEach-Object {$_.Id};exit 0"),'Close Vial and retry')
        stage=vial.with_name('Vial-stage-'+uuid.uuid4().hex[:8])
        shutil.copytree(src,stage)
        def register():
            need(sha(vial/'Vial.exe')==sha(src/'Vial.exe'),'Vial copy mismatch')
            save(root/'Reports/vial-active.json',dict(version=v,hash=sha(vial/'Vial.exe')))
        swap(vial,stage,lambda:None,register)
    need(installed(k)==v,'Post-install validation failed')
if __name__=='__main__':
    if sys.argv[1]=='apply':
        _,_,k,v,d,h=sys.argv;apply(k,v,Path(d),h)
    elif sys.argv[1]=='sync':sync()
    elif sys.argv[1]=='register':sync(True)
    elif sys.argv[1]=='check':
        for k in spec:
            print(k,installed(k),manifest(k,read(scoop/f'buckets/extras/bucket/{k}.json'))['version'])
