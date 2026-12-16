# Windows x64. A staging test never registers tasks or starts the desktop.
[CmdletBinding(DefaultParameterSetName='Plan')]
param(
 [Parameter(ParameterSetName='Setup',Mandatory)][switch]$Apply,
 [Parameter(ParameterSetName='Stage',Mandatory)][switch]$Stage,
 [Parameter(ParameterSetName='Stage',Mandatory)][string]$UniZip,
 [Parameter(ParameterSetName='Stage',Mandatory)][string]$VialZip,
 [string]$HidRoot
)
$ErrorActionPreference='Stop'
$repo=(Get-Item $PSScriptRoot).Parent.Parent.FullName
$apps=Get-Content "$PSScriptRoot/HomePC-apps.json" -Raw|ConvertFrom-Json
$core=& "$PSScriptRoot/install.ps1" -Plan -HomePC -Profiles full,desktop -Bar yasb -Theme catppuccin|ConvertFrom-Json
$helpers=@{
 'vial-helper/vial-helperd.exe'='88AEFC58CC5D4D1F6C9F07AD34DF4D56B8E1549636477AF4223184AE72E3D394'
 'zmk-yasb/zmk-helperd.exe'='969778A3CE6BAF99B6D7899EADA4477234EEB38967926A56DD7ED17D39EF3C89'
}
if(!$HidRoot){
 $HidRoot=Get-PSDrive -PSProvider FileSystem|ForEach-Object {Join-Path $_.Root 'HOMEPC-HID-20261214'}|Where-Object {Test-Path -LiteralPath $_ -ErrorAction SilentlyContinue}|Select-Object -First 1
}
function Assert-Hash($file,$hash){
 if(!(Test-Path -LiteralPath $file -PathType Leaf) -or (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $hash){throw "Missing file or SHA256 mismatch: $file"}
}
function Install-Helpers($base){
 foreach($key in $helpers.Keys){
  $dest=Join-Path $base $key
  if(!(Test-Path -LiteralPath $dest)){
   if(!$HidRoot){throw 'Connect HOMEPC-HID-20261214 or specify -HidRoot'}
   $from=Join-Path $HidRoot (Split-Path $dest -Leaf)
   Assert-Hash $from $helpers[$key]
   [IO.Directory]::CreateDirectory((Split-Path $dest))|Out-Null
   [IO.File]::Copy($from,$dest,$false)
  }
  Assert-Hash $dest $helpers[$key]
 }
}
function Install-Portable($archive,$url,$hash,$target,$entry,$scratch){
 if(Test-Path -LiteralPath $target){
  if(!(Test-Path -LiteralPath "$target/$entry")){throw "Inspect existing directory: $target"}
  return
 }
 if(!$archive){
  $archive=Join-Path $scratch (Split-Path $url -Leaf)
  Invoke-WebRequest -Uri $url -OutFile $archive
 }
 Assert-Hash $archive $hash
 $temp=Join-Path $scratch ([guid]::NewGuid().ToString())
 Expand-Archive -LiteralPath $archive -DestinationPath $temp
 if(!(Test-Path -LiteralPath "$temp/$entry")){throw "Missing $entry"}
 [IO.Directory]::CreateDirectory((Split-Path $target))|Out-Null
 [IO.Directory]::Move($temp,$target)
}
function Install-Updates($base,$programs,$scratch){
 $ui="$base/UniGetUI"
 $v=Get-Content "$PSScriptRoot/UpdateCenter/baseline/vial.json" -Raw|ConvertFrom-Json
 Install-Portable $VialZip $v.url $v.hash "$programs/Vial-0.7.5-portable" 'Vial/Vial.exe' $scratch
 Assert-Hash "$programs/Vial-0.7.5-portable/Vial/Vial.exe" 'a5c595c6404bef95eaae141b6ef7bd99d4367558319ed6e2365ac790092a5d86'
 Install-Portable $UniZip 'https://github.com/Devolutions/UniGetUI/releases/download/v2027.1.0/UniGetUI.x64.zip' 'c5cba7e3435b7204f54b36b6a2149b14e6a4297d37eb0fab4f8081d908b30b5c' $ui 'UniGetUI.exe' $scratch
 foreach($name in 'ForceUniGetUIPortable','uniget.exe'){if(!(Test-Path "$ui/$name")){throw "Missing $name"}}
 Assert-Hash "$ui/UniGetUI.exe" 'BF30D4D48EFFE7EDF9485C20BF75C2D1C2053A6717E15780F4CC3C7767E5CE44'
 if(Test-Path "$ui/Settings/Configuration/AutomaticallyUpdatePackages"){throw 'Review automatic package updates first'}
 $src="$PSScriptRoot/UpdateCenter"
 foreach($f in Get-ChildItem $src -File -Recurse){
  $relative=[IO.Path]::GetRelativePath($src,$f.FullName)
  $dest=if($relative -like 'Configuration*'){"$ui/Settings/$relative"}else{"$base/$relative"}
  [IO.Directory]::CreateDirectory((Split-Path $dest))|Out-Null
  if(!(Test-Path -LiteralPath $dest)){[IO.File]::Copy($f.FullName,$dest,$false)}
  Assert-Hash $dest (Get-FileHash $f.FullName).Hash
 }
}
function New-IdleCheck($base){
 $name='HOMEPC-UpdateCenter-Idle'
 $exe="$env:LOCALAPPDATA\Programs\Python\Python314\pythonw.exe"
 if(!(Test-Path $exe)){throw 'Python 3.14 pythonw.exe missing'}
 $arguments='-B "'+$base+'\idle_updates.py"'
 $t=Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
 if(!$t){
  $action=New-ScheduledTaskAction -Execute $exe -Argument $arguments -WorkingDirectory $base
  $trigger=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(30) -RepetitionInterval (New-TimeSpan -Minutes 30)
  $settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([timespan]::Zero)
  $who=New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
  Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Principal $who|Out-Null
  $t=Get-ScheduledTask -TaskName $name
 }
 if($t.Actions.Execute -ne $exe -or $t.Actions.Arguments -ne $arguments -or $t.Actions.WorkingDirectory -ne $base -or $t.Triggers.Repetition.Interval -ne 'PT30M' -or $t.Principal.RunLevel -ne 'Limited' -or $t.State -eq 'Disabled'){throw "Check $name"}
}
if(!$Apply -and !$Stage){
 [pscustomobject]@{Core=$core;Extra=$apps;Docker='per-user';Baku='CLI + Codex skill';HID=$HidRoot;Manual="$PSScriptRoot/HOMEPC.md"}|ConvertTo-Json -Depth 6
 return
}
if($Stage){
 $tmp=New-TemporaryFile
 $root="$($tmp.FullName).stage"
 try{
  foreach($pass in 1,2){
   Install-Helpers "$root/Programs"
   Install-Updates "$root/UpdateCenter" "$root/Programs" $root
  }
  'PASS: portable apps, HID and configuration staged twice'
 }finally{
  if(Test-Path -LiteralPath $root){[IO.Directory]::Delete($root,$true)}
  $tmp.Delete()
 }
 return
}
$currentSource=chezmoi source-path
if($LASTEXITCODE -or [IO.Path]::GetFullPath($currentSource) -ne $repo){throw 'Run from active chezmoi source'}
if(![Environment]::Is64BitProcess -or [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole('Administrator')){throw 'Use ordinary x64 PowerShell 7'}
if(Get-Process Flow.Launcher -ErrorAction SilentlyContinue){throw 'Exit Flow Launcher from the tray first'}
$report="$env:LOCALAPPDATA\HOMEPC-restore.txt"
$failed=[Collections.Generic.List[string]]::new()
"HOMEPC $(Get-Date -Format s) - see $PSScriptRoot/HOMEPC.md"|Set-Content $report
function Invoke-Step($label,[scriptblock]$work){
 Write-Host "== $label"
 try{& $work;"OK $label"|Add-Content $report}
 catch{$failed.Add($label);Write-Warning "$label - $_";"FAILED $label - $_"|Add-Content $report}
}
$base="$HOME\WorkingFolder\UpdateCenter"
$programs="$env:LOCALAPPDATA\Programs"
Invoke-Step HID {Install-Helpers $programs}
Invoke-Step Desktop {& "$PSScriptRoot/restore.ps1" -Profiles full,desktop -HomePC -Apply}
Invoke-Step UniGetUI {
 $scratch=[IO.Directory]::CreateTempSubdirectory('homepc-')
 try{Install-Updates $base $programs $scratch.FullName}finally{$scratch.Delete($true)}
 New-IdleCheck $base
}
Invoke-Step UpdateSources {
 if($failed.Contains('UniGetUI') -or $failed.Contains('Desktop')){throw 'Repair desktop and UniGetUI first'}
 & "$programs\Python\Python314\python.exe" -B "$base\native.py" register
 if($LASTEXITCODE){throw 'Check Scoop extras and installed versions'}
 foreach($id in 'homepc-leopardwm','homepc-yasb','homepc-vial'){
  if(!(Test-Path "$HOME/scoop/buckets/homepc-updates/bucket/$id.json")){throw "Missing local manifest $id"}
  if(!(Test-Path "$HOME/scoop/apps/$id/current/scoop-manifest.json")){
   scoop install "homepc-updates/$id"
   if($LASTEXITCODE){throw "Scoop failed: $id"}
  }
  if(!(Test-Path "$HOME/scoop/apps/$id/current/scoop-manifest.json")){throw "Unverified Scoop package $id"}
 }
}
foreach($source in 'winget','msstore'){
 foreach($id in $apps.$source){
  Invoke-Step $id {
   $opts=@('--source',$source,'--id',$id,'--exact','--accept-source-agreements','--disable-interactivity')
   winget list @opts *> $null
   if($LASTEXITCODE){
    winget install @opts --no-upgrade --accept-package-agreements
    if($LASTEXITCODE -notin @(0,3010)){throw "WinGet exit $LASTEXITCODE"}
    winget list @opts *> $null
    if($LASTEXITCODE){throw 'Installation not confirmed by winget list'}
   }
  }
 }
}
Invoke-Step Baku {& "$PSScriptRoot/Install-Baku.ps1" -Apply}
Invoke-Step Docker {& "$PSScriptRoot/Install-DockerDesktop.ps1"}
Write-Host "Report: $report"
if($failed.Count){throw "Review failed steps: $($failed -join ', ')"}
