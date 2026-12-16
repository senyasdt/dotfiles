[CmdletBinding()]
param([switch]$Apply)
$ErrorActionPreference='Stop'
$root=Join-Path $env:LOCALAPPDATA 'baku'
$ba=Join-Path $root 'bin\ba.cmd'
$src=Join-Path $root 'current\skills\baku'
$skills=Join-Path $HOME '.codex\skills'
$dst=Join-Path $skills 'baku'
if($Apply -and !(Test-Path -LiteralPath $ba)){
    $installer=(curl.exe -fsSL --retry 3 --max-time 120 'https://anoma.ly/release/baku/cli/stable/install-ps1') -join [Environment]::NewLine
    if($LASTEXITCODE){throw 'Baku installer download failed'}
    & ([scriptblock]::Create($installer)) -Version '0.7.2'
}
if(!(Test-Path "$src\SKILL.md")){throw 'Baku skill missing from installation'}
if($Apply -and !(Test-Path -LiteralPath $dst)){
    New-Item -ItemType Directory -Force $skills | Out-Null
    Copy-Item -LiteralPath $src -Destination $dst -Recurse
}
foreach($file in Get-ChildItem -LiteralPath $src -File -Force -Recurse){
    $copy=Join-Path $dst $file.FullName.Substring($src.Length+1)
    if((Get-FileHash -LiteralPath $copy).Hash -ne (Get-FileHash -LiteralPath $file.FullName).Hash){
        throw "Review existing skill before updating $copy"
    }
}
if([Environment]::GetEnvironmentVariable('Path','User').Split(';') -notcontains "$root\bin"){throw 'Missing Baku user PATH'}
& $ba --version
if($LASTEXITCODE){throw 'Baku CLI failed'}
$session='verify-'+[guid]::NewGuid().ToString('N').Substring(0,12)
try {
    & $ba --session $session session.ping
    if($LASTEXITCODE){throw 'Baku ping failed'}
} finally {
    & $ba --session $session session.shutdown
    if($LASTEXITCODE){throw 'Baku shutdown failed'}
}
