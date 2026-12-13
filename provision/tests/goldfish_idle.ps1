$ErrorActionPreference='Stop'
Import-Module PSReadLine
$src=Get-Content -Raw dot_config/powershell/profile.ps1
. ([scriptblock]::Create($src.Substring($src.IndexOf('function Start-Goldfish'),$src.IndexOf('function Show-Workstation')-$src.IndexOf('function Start-Goldfish'))))
Start-GoldfishAnimation "$pwd/dot_config/wezterm/goldfish.txt" 1
$sub=Get-EventSubscriber -SubscriptionId $script:goldfishSubscription
$s=$sub.Action.Module.SessionState.PSVariable.GetValue('fishState')
if($s.Frames.Count -ne 8){throw "bad frames"}
$s.Marker=Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
$s.UI=[pscustomobject]@{WindowPosition=@{X=0;Y=0};WindowSize=@{Width=90};CursorPosition=@{Y=18}; Screen=$s.Frames[0]}
$s.UI | Add-Member ScriptMethod GetBufferContents {param($r) foreach($c in $this.Screen.ToCharArray()){[pscustomobject]@{Character=$c}}}
$s.Clock=[pscustomobject]@{ElapsedMilliseconds=0}
foreach($idx in 1..17) {
 $s.Clock.ElapsedMilliseconds=300*$idx
 New-Event -SourceIdentifier PowerShell.OnIdle | Out-Null; Start-Sleep -Milliseconds 50; if ($sub.Action.Error.Count) { throw $sub.Action.Error[0] }
 $expected=$idx % 8
 if($s.Index -ne $expected){throw "at $idx expected $expected actual $($s.Index)"}
 $s.UI.Screen=$s.Frames[$s.Index]
}
$s.UI | Add-Member ScriptMethod SetBufferContents {param($point,$snapshot) $this.Screen=-join $snapshot.Character}
try {
 [IO.File]::WriteAllText($s.Marker,'')
 New-Event -SourceIdentifier PowerShell.OnIdle | Out-Null
 Start-Sleep -Milliseconds 60
 if (!$s.Snapshot) {throw 'Banner was not hidden'}
 $s.UI.Screen=' '*384
} finally { [IO.File]::Delete($s.Marker) }
New-Event -SourceIdentifier PowerShell.OnIdle | Out-Null
Start-Sleep -Milliseconds 60
if ($s.Snapshot -or $s.UI.Screen -cne $s.Frames[$s.Index]) {throw 'Banner not restored'}
$s.UI.Screen = 'x'*384
$s.Clock.ElapsedMilliseconds=9300
New-Event -SourceIdentifier PowerShell.OnIdle | Out-Null
Start-Sleep -Milliseconds 50
if(Get-EventSubscriber -SubscriptionId $sub.SubscriptionId -ErrorAction SilentlyContinue){throw "still active"}
[Console]::WriteLine(); 'animation passed'
