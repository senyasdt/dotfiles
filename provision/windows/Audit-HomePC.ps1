# Read-only. Keep the output local.
param([switch]$Inventory)
$ErrorActionPreference='Stop'
$src=(Get-Item $PSScriptRoot).Parent.Parent.FullName
$plan=& "$PSScriptRoot/HomePC.ps1"|ConvertFrom-Json
$head=git -C $src rev-parse HEAD
if($LASTEXITCODE){throw 'Missing Git history'}
$dirty=@(git -C $src status --porcelain)
$remote=git -C $src ls-remote origin refs/heads/master
$verified=(!$LASTEXITCODE -and $head -eq ($remote -split '\s+')[0] -and !$dirty.Count)
$env:CHEZMOI_PROFILES='full,desktop'
$drift=@(chezmoi --source $src status --exclude externals,scripts)
if($LASTEXITCODE){throw 'chezmoi status failed'}
$r=[ordered]@{
 Active=([IO.Path]::GetFullPath((chezmoi source-path)) -eq $src)
 Head=$head;CleanSourceMatchesMaster=$verified;GitChanges=$dirty;ProfileDifferences=$drift
 Startup=(Test-Path (Join-Path ([Environment]::GetFolderPath('Startup')) 'Desktop Session.lnk'))
 Tasks=@(foreach($n in 'Druzh YASB App Sync','HOMEPC-UpdateCenter-Idle'){
  $t=Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
  [pscustomobject]@{Task=$n;State=if($t){[string]$t.State}else{'Unverified'};LastExit=if($t){(Get-ScheduledTaskInfo $t).LastTaskResult}}
 })
 Missing=@(foreach($n in '.config/desktop-customization/yasb-catppuccin/DesktopBridge.exe','.config/desktop-customization/script-launcher/ScriptLauncher.exe','AppData/Local/YASB-Grouped-2.0.9/yasb.exe','AppData/Roaming/FlowLauncher/Plugins/PersonalAppLibrary-1.0.0/Flow.Launcher.Plugin.PersonalLibrary.dll','WorkingFolder/UpdateCenter/UniGetUI/UniGetUI.exe','WorkingFolder/UpdateCenter/UniGetUI/Settings/Configuration/EnableDrivers','AppData/Local/Programs/vial-helper/vial-helperd.exe','AppData/Local/Programs/zmk-yasb/zmk-helperd.exe','AppData/Local/nvim/init.lua','AppData/Local/nvim-lite/init.lua'){
  if(!(Test-Path "$HOME/$n")){$n}
 })
}
if($Inventory){
 $file=Join-Path ([IO.Path]::GetTempPath()) ("apps-"+[guid]::NewGuid()+".json")
 try{
  winget export -o $file --disable-interactivity --accept-source-agreements *> $null
  if($LASTEXITCODE){throw 'Cannot export WinGet inventory'}
  $ids=@((Get-Content $file -Raw|ConvertFrom-Json).Sources.Packages.PackageIdentifier)
 }finally{if(Test-Path -LiteralPath $file){[IO.File]::Delete($file)}}
 $targets=@($plan.Core.Winget)+@($plan.Extra.winget)+@('Git.Git','twpayne.chezmoi','Docker.DockerDesktop')
 $r.UnmatchedWingetIds=@($ids|Where-Object {$_ -notin $targets})
 $r.NotInWingetExport=@($targets|Where-Object {$_ -notin $ids})
 $r.Scoop=@(Get-ChildItem "$HOME/scoop/apps" -Directory -Name)
 $r.Store=@(Get-AppxPackage|Where-Object {!$_.IsFramework -and !$_.NonRemovable -and !$_.IsResourcePackage}|Select-Object -ExpandProperty Name -Unique)
 $r.LocalPrograms=@(Get-ChildItem "$env:LOCALAPPDATA/Programs" -Directory -Name)
 $r.Registry=@(Get-ItemProperty 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*','HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*','HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*'|Where-Object DisplayName|Select-Object -ExpandProperty DisplayName -Unique)
}
[pscustomobject]$r|ConvertTo-Json -Depth 5
