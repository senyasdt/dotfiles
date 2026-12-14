"""Free, local release policy for homepc-* Scoop packages."""
import hashlib,json,os,subprocess,tempfile,urllib.request,zipfile,shutil
from datetime import datetime,timezone,timedelta
from pathlib import Path

DAYS=7
REPORTS=Path.home()/'WorkingFolder/UpdateCenter/Reports'
HISTORY=REPORTS/'release-history.json'
STATUS=REPORTS/'release-status.json'
SIGNER='CN=SignPath Foundation, O=SignPath Foundation, L=Lewes, S=Delaware, C=US'
def now(): return datetime.now(timezone.utc)
def load(p):
    return json.loads(p.read_text('utf8')) if p.exists() else {}
def store(p,obj):
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False,mode='w',encoding='utf8') as f:
        json.dump(obj,f,indent=2,ensure_ascii=False)
    os.replace(f.name,p)
def require(ok,reason):
    if not ok: raise RuntimeError(reason)
def timestamp(s):
    dt=datetime.fromisoformat(s)
    require(dt.tzinfo is not None,'missing timezone')
    return dt.astimezone(timezone.utc)
def fetch(repo,v):
    u=f'https://api.github.com/repos/{repo}/releases/tags/v{v}'
    req=urllib.request.Request(u,headers={'User-Agent':'HomePC-release-check','Accept':'application/vnd.github+json'})
    with urllib.request.urlopen(req,timeout=12) as response:
        require(response.geturl()==u,'unexpected redirect')
        return json.load(response)
def inspect(x,r,prior=None):
    v=x['version']
    require(r['tag_name']=='v'+v and r['draft'] is False and r['prerelease'] is False,'not a stable release')
    matches=[a for a in r['assets'] if a['browser_download_url']==x['url'].split('#')[0]]
    require(len(matches)==1 and matches[0]['state']=='uploaded','missing release asset')
    a=matches[0]
    require(a.get('digest')=='sha256:'+x['hash'],'GitHub / Scoop SHA256 mismatch or unavailable')
    stamp=max(timestamp(r['published_at']),timestamp(a['created_at']),timestamp(a['updated_at']))
    record=dict(release=r['id'],asset=a['id'],sha256=x['hash'],published=r['published_at'],
                updated=a['updated_at'],eligible=(stamp+timedelta(days=DAYS)).isoformat())
    require(prior is None or prior==record,'release changed since first observation')
    return record
def check(k,x,force=False,current=False):
    state=load(STATUS)
    v=x['version']
    key=k+'/'+v
    prev=state.get(k,{})
    t=now()
    if not force and prev.get('version')==v and prev.get('hash')==x['hash'] and prev.get('checked'):
        age=(t-timestamp(prev['checked'])).total_seconds()
        if 0<=age<86400 and (current or prev['state']!='installed') and not (prev['state']=='waiting' and t>=timestamp(prev['eligible'])):
            return prev['state']=='eligible'
    s=dict(version=v,hash=x['hash'],checked=t.isoformat(),state='blocked')
    try:
        history=load(HISTORY)
        repo=x['homepage'].split('https://github.com/')[1]
        record=inspect(x,fetch(repo,v),history.get(key))
        if key not in history:
            history[key]=record
            store(HISTORY,history)
        s['eligible']=record['eligible']
        s['state']='installed' if current else ('eligible' if t>=timestamp(record['eligible']) else 'waiting')
    except Exception as exc:
        s['reason']=str(exc)[:240]
    state[k]=s
    store(STATUS,state)
    if force and s['state']=='blocked':raise RuntimeError(s['reason'])
    return s['state']=='eligible'
def mark_installed(k,v,h):
    state=load(STATUS)
    if state.get(k,{}).get('version')==v and state[k]['hash']==h:
        state[k]['state']='installed'
        store(STATUS,state)
def scan(target):
    exe=Path(r'C:\ProgramData\Microsoft\Windows Defender\Platform\CurrentVersion\MpCmdRun.exe')
    if not exe.is_file():exe=Path(r'C:\Program Files\Windows Defender\MpCmdRun.exe')
    subprocess.run([str(exe),'-Scan','-ScanType','3','-File',str(target),'-DisableRemediation'],
                   check=True,timeout=240,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
def signature(path):
    script="""$ErrorActionPreference='Stop'
    $s=Get-AuthenticodeSignature -LiteralPath $env:HOMEPC_VERIFY_FILE
    @{status=$s.Status.ToString();subject=$s.SignerCertificate.Subject} | ConvertTo-Json -Compress"""
    proc=subprocess.run(['pwsh.exe','-NoProfile','-NonInteractive','-Command',script],
        env=dict(os.environ,HOMEPC_VERIFY_FILE=str(path)),capture_output=True,timeout=80,check=True)
    return json.loads(proc.stdout.decode('utf-8-sig'))
def validate_signature(k,s):
    if k=='yasb':
        require(s['status']=='Valid' and s['subject']==SIGNER,'YASB signer changed or invalid')
    else:
        require(s['status'] in ('NotSigned','Valid'),'invalid executable signature')
def audit(k,x,path):
    require(hashlib.sha256(path.read_bytes()).hexdigest()==x['hash'],'download hash mismatch')
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        f=work/('package.msi' if k=='yasb' else 'package.zip')
        shutil.copyfile(path,f)
        require(hashlib.sha256(f.read_bytes()).hexdigest()==x['hash'],'staging hash mismatch')
        scan(f)
        if k=='yasb': files=[f]
        else:
            out=work/'unpacked'
            with zipfile.ZipFile(f) as z:
                require(sum(i.file_size for i in z.infolist())<1024**3,'oversized archive')
                z.extractall(out)
            scan(out)
            files=list(out.rglob('*.exe'))
            require(any(p.name.lower()==k+'.exe' for p in files),'missing app executable')
        signatures={}
        for file in files:
            s=signature(file)
            validate_signature(k,s)
            signatures[str(file.relative_to(work))]=s
        store(REPORTS/f'audit-{k}-{x["version"]}.json',dict(checked=now().isoformat(),
            sha256=x['hash'],defender='passed',signatures=signatures))
        return signatures
