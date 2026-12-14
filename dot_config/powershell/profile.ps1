$env:PSModulePath = (Join-Path $HOME ".local\share\PowerShellModules") + ";" + $env:PSModulePath
function Test-Command {
    param([Parameter(Mandatory = $true)][string]$Name)

    return [bool](Get-Command -Name $Name -ErrorAction SilentlyContinue)
}

function Import-VcVarsEnvironment {
    if ($script:VcVarsLoaded) {
        return
    }

    $vcvars = "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
    if (-not (Test-Path -LiteralPath $vcvars)) {
        return
    }

    $cmdOutput = & cmd.exe /d /s /c "`"$vcvars`" >nul && set"
    foreach ($line in $cmdOutput) {
        $separator = $line.IndexOf("=")
        if ($separator -lt 1) {
            continue
        }

        $name = $line.Substring(0, $separator)
        $value = $line.Substring($separator + 1)
        Set-Item -Path "Env:$name" -Value $value
    }

    $script:VcVarsLoaded = $true
}

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
$machinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
$env:Path = (@($userPath, $machinePath) | Where-Object { $_ }) -join ";"

$env:VISUAL = "nvim"
$env:EDITOR = "nvim"

if ((Test-Command python) -and (-not (Test-Command python3))) {
    Set-Alias python3 python -ErrorAction SilentlyContinue
}

$terminalSync = Join-Path $HOME ".config/wezterm/terminal-sync"
$terminalRoles = $null
if (Test-Path -LiteralPath "$terminalSync/roles.json") {
    try {
        $terminalRoles = [IO.File]::ReadAllText("$terminalSync/roles.json") | ConvertFrom-Json -ErrorAction Stop
        $fzfStyle = [IO.File]::ReadAllText("$terminalSync/fzf.txt").Trim()
        if ($fzfStyle -match '^--color=[a-zA-Z0-9+#,:-]+$' -and !([string]$env:FZF_DEFAULT_OPTS).Contains($fzfStyle)) {
            $env:FZF_DEFAULT_OPTS = "$env:FZF_DEFAULT_OPTS $fzfStyle".Trim()
        }
    } catch { Write-Verbose "No shared terminal palette available" }
}

if (Get-Module -ListAvailable -Name PSReadLine) {
    Import-Module PSReadLine -ErrorAction SilentlyContinue

    try {
        $predictionSource = if ($PSVersionTable.PSVersion.Major -ge 7) { "HistoryAndPlugin" } else { "History" }
        Set-PSReadLineOption -PredictionSource $predictionSource -ErrorAction Stop
        Set-PSReadLineOption -PredictionViewStyle InlineView -ErrorAction Stop
    }
    catch {
    }

    try {
        Set-PSReadLineOption -BellStyle None -ErrorAction Stop
        Set-PSReadLineOption -HistorySearchCursorMovesToEnd -ErrorAction Stop
        if ($terminalRoles) {
            $colors = @{}
            foreach ($item in $terminalRoles.PSObject.Properties) {
                if ($item.Value -match '^#[0-9a-f]{6}$' -and $item.Name -ne 'Selection') {
                    $colors[$item.Name] = $item.Value
                }
            }
            $sel = $terminalRoles.Selection
            if ($sel -match '^#[0-9a-f]{6}$') {
                $rgb = 1,3,5 | ForEach-Object { [Convert]::ToInt32($sel.Substring($_,2),16) }
                $colors.Selection = "$([char]27)[48;2;$($rgb -join ';')m"
            }
            Set-PSReadLineOption -Colors $colors -ErrorAction Stop
        }
    }
    catch {
    }

    try { Set-PSReadLineKeyHandler -Key UpArrow -Function HistorySearchBackward -ErrorAction Stop } catch {}
    try { Set-PSReadLineKeyHandler -Key DownArrow -Function HistorySearchForward -ErrorAction Stop } catch {}
    try { Set-PSReadLineKeyHandler -Chord Tab -Function MenuComplete -ErrorAction Stop } catch {}
}

if (Get-Module -ListAvailable -Name posh-git) {
    Import-Module posh-git -ErrorAction SilentlyContinue
}

if (Get-Module -ListAvailable -Name Terminal-Icons) {
    Import-Module Terminal-Icons -ErrorAction SilentlyContinue
}

if ((Get-Module -ListAvailable -Name PSFzf) -and (Test-Command fzf)) {
    Import-Module PSFzf -ErrorAction SilentlyContinue
    Set-PsFzfOption -PSReadlineChordProvider "Ctrl+t" -PSReadlineChordReverseHistory "Ctrl+r"
}

if (Test-Command zoxide) {
    Invoke-Expression (& { (zoxide init powershell --cmd cd | Out-String) })
}

function dev {
    $devRoot = if ($env:DEV_HOME) { $env:DEV_HOME } else { Join-Path $HOME "dev" }
    Set-Location -Path $devRoot
}

function y {
    if (-not (Test-Command yazi)) {
        Write-Warning "yazi is not installed."
        return
    }

    $tmp = [System.IO.Path]::GetTempFileName()
    try {
        yazi @args --cwd-file="$tmp"
        $cwd = (Get-Content -LiteralPath $tmp -Raw).Trim()
        if ($cwd -and (Test-Path -LiteralPath $cwd)) {
            Set-Location -LiteralPath $cwd
        }
    }
    finally {
        Remove-Item -LiteralPath $tmp -ErrorAction SilentlyContinue
    }
}

if (Test-Command nvim) {
    $script:NvimExe = (Get-Command nvim -CommandType Application | Select-Object -First 1).Source

    function nvim {
        Import-VcVarsEnvironment

        $fullConfig = Join-Path $env:LOCALAPPDATA "nvim"
        $liteConfig = Join-Path $env:LOCALAPPDATA "nvim-lite"

        if (Test-Path -LiteralPath $fullConfig) {
            & $script:NvimExe @args
        }
        elseif (Test-Path -LiteralPath $liteConfig) {
            $env:NVIM_APPNAME = "nvim-lite"
            try {
                & $script:NvimExe @args
            }
            finally {
                Remove-Item Env:NVIM_APPNAME -ErrorAction SilentlyContinue
            }
        }
        else {
            & $script:NvimExe -u NONE -i NONE @args
        }
    }

    function vim { nvim @args }
}

if (Test-Command bat) {
    Remove-Item Alias:cat -ErrorAction SilentlyContinue
    function cat { bat --paging=never --style=plain @args }
}

if (Test-Command eza) {
    if (Get-Alias ls -ErrorAction SilentlyContinue) {
        Remove-Item Alias:ls -ErrorAction SilentlyContinue
    }
    function ls { eza --long --all --group --icons=auto @args }
}

if ((Test-Command lazygit) -and !(Test-Command lg)) {
    Set-Alias lg lazygit
}

if (Test-Command chezmoi) {
    Set-Alias ch chezmoi -ErrorAction SilentlyContinue
}

$doctorScript = Join-Path $HOME ".config/powershell/doctor.ps1"
if (Test-Path -LiteralPath $doctorScript) {
    function doctor-vial {
        & $doctorScript @args
    }

    Set-Alias vdoctor doctor-vial -ErrorAction SilentlyContinue
}

function Start-GoldfishAnimation {
    param([string]$Art, [int]$Top)
    if ($script:goldfishSubscription) {
        Unregister-Event -SubscriptionId $script:goldfishSubscription -Force -ErrorAction SilentlyContinue
        $script:goldfishSubscription = $null
    }
    if ($Top -lt 0 -or !(Get-Module PSReadLine) -or $Host.Name -ne 'ConsoleHost') { return }
    $motion = [IO.File]::ReadAllText([IO.Path]::ChangeExtension($Art, 'json')) | ConvertFrom-Json
    $base = ([IO.File]::ReadAllLines($Art) | ForEach-Object { ($_ -replace '\$[1-5]', '').PadRight(24) }) -join ''
    if ($base.Length -ne 384) { return }
    $frames = foreach ($i in 0..7) {
        $chars = $base.ToCharArray()
        foreach ($track in $motion.tracks) {
            $y, $x, $color, $glyphs = $track
            if ($y -notin 1..16 -or $x -notin 1..24 -or $color -notin 31..36 -or $glyphs -cnotmatch '^[ -~]{8}$') { return }
            $chars[($y-1)*24+$x-1] = $glyphs[$i]
        }
        -join $chars
    }
    $state = @{
        Marker = Join-Path (Split-Path -Parent $Art) 'welcome.disabled'
        Snapshot = $null
        UI = $Host.UI.RawUI
        Rect = [System.Management.Automation.Host.Rectangle]::new(2, $Top, 25, ($Top+15))
        Frames = $frames
        Motion = $motion
        Clock = [Diagnostics.Stopwatch]::StartNew()
        Index = 0
    }
    # PSReadLine raises OnIdle while waiting for input with an empty line.
    # No timer thread can write into a running foreground application.
    $tick = {
        $s = $script:fishState
        if (!$s) { return }
        $now = $s.Clock.ElapsedMilliseconds
        try {
            $ui = $s.UI
            $rect = $s.Rect
            $origin = $ui.WindowPosition
            if ($ui.WindowSize.Width -lt 68 -or $origin.X -ne 0) { throw 'Banner outside viewport' }
            $hidden = [IO.File]::Exists($s.Marker)
            if ($null -ne $s.Snapshot) {
                if ($hidden) { return }
                $box = $s.Box
                if ($box.Top -lt $origin.Y -or $box.Right -ge $ui.WindowSize.Width -or
                    $ui.CursorPosition.Y -le $box.Bottom) { throw 'Banner moved' }
                foreach ($cell in $ui.GetBufferContents($box)) {
                    if ($cell.Character -ne ' ') { throw 'Banner space reused' }
                }
                $ui.SetBufferContents([System.Management.Automation.Host.Coordinates]::new(0,$box.Top), $s.Snapshot)
                $s.Snapshot = $null
            }
            # A prompt or a command may have scrolled the banner up a few rows.
            # Never write unless the full previous frame still matches.
            $matched = $false
            for ($shift = 0; $shift -le 4 -and $rect.Top -ge $origin.Y; $shift++) {
                $cells = $ui.GetBufferContents($rect)
                $text = [Text.StringBuilder]::new(384)
                foreach ($cell in $cells) { [void]$text.Append($cell.Character) }
                if ($text.ToString() -ceq $s.Frames[$s.Index]) {
                    $matched = $true
                    $s.Rect = $rect
                    break
                }
                $rect = [System.Management.Automation.Host.Rectangle]::new(2, ($rect.Top-1), 25, ($rect.Bottom-1))
            }
            if (!$matched -or $ui.CursorPosition.Y -le $rect.Bottom) { throw 'Banner replaced' }
            if ($hidden) {
                $s.Box = [System.Management.Automation.Host.Rectangle]::new(0,$rect.Top,($ui.WindowSize.Width-1),$rect.Bottom)
                $s.Snapshot = $ui.GetBufferContents($s.Box)
                $esc = [char]27
                $clear = foreach ($row in $rect.Top..$rect.Bottom) { "$esc[$($row-$origin.Y+1);1H$esc[2K" }
                [Console]::Write("${esc}7$(-join $clear)${esc}8")
                return
            }
            $next = [int]([Math]::Floor($now / $s.Motion.frameMs) % 8)
            if ($next -eq $s.Index) { return }
            $esc = [char]27
            $out = [Text.StringBuilder]::new("${esc}7")
            foreach ($track in $s.Motion.tracks) {
                $y, $x, $color, $glyphs = $track
                if ($glyphs[$next] -ceq $glyphs[$s.Index]) { continue }
                $row = $rect.Top - $origin.Y + $y
                [void]$out.Append("$esc[$row;$($x+2)H$esc[1;$($color)m$($glyphs[$next])")
            }
            [Console]::Write($out.Append("${esc}8").ToString())
            $s.Index = $next
        } catch {
            Unregister-Event -SubscriptionId $eventSubscriber.SubscriptionId -Force -ErrorAction SilentlyContinue
        }
    }
    $job = Register-EngineEvent -SourceIdentifier PowerShell.OnIdle -Action $tick
    $job.Module.SessionState.PSVariable.Set("fishState", $state)
    $script:goldfishSubscription = (Get-EventSubscriber -SourceIdentifier PowerShell.OnIdle |
        Where-Object { $_.Action -eq $job }).SubscriptionId
}

function Show-GoldfishBanner {
    param([string]$Art)
    # Five leading rows place the title on row five of the fish (one row of logo padding).
    # Keep Fastfetch's native config and leave stdin attached to the console.
    $layout = 'break:break:break:break:break:title:break:os:kernel:shell:uptime:memory:break:colors'
    fastfetch --structure $layout --logo-type file --logo $Art --logo-padding-top 1 --logo-padding-left 2 --logo-padding-right 2 `
        --logo-color-1 yellow --logo-color-2 cyan --logo-color-3 blue --logo-color-4 magenta --logo-color-5 red
}

function Show-WorkstationInfo {
    if ([IO.File]::Exists((Join-Path $HOME '.config/wezterm/welcome.disabled'))) { return }
    if (!(Test-Command fastfetch)) { return }
    $art = Join-Path $HOME '.config/wezterm/goldfish.txt'
    # A directly launched pwsh can be hosted by Terminal without WT_SESSION.
    $directConsole = $Host.Name -eq 'ConsoleHost' -and $Host.UI.SupportsVirtualTerminal -and
        !$env:TERM_PROGRAM -and !$env:SSH_CONNECTION -and !$env:ConEmuPID -and !$env:ANSICON
    if ((!$env:WT_SESSION -and !$directConsole) -or [Console]::IsOutputRedirected -or $env:TERM_PROGRAM -eq 'vscode' -or !(Test-Path -LiteralPath $art)) {
        fastfetch
        return
    }
    if ([Console]::WindowWidth -lt 68 -or [Console]::WindowHeight -lt 19) {
        fastfetch --logo-type none
        return
    }
    $fishTop = [Console]::CursorTop + 1
    Show-GoldfishBanner -Art $art
    if ($LASTEXITCODE -eq 0) {
        try { Start-GoldfishAnimation -Art $art -Top $fishTop } catch { Write-Verbose $_ }
    }
}

function Switch-WorkstationWelcome {
    $marker = Join-Path $HOME '.config/wezterm/welcome.disabled'
    if ([IO.File]::Exists($marker)) {
        [IO.File]::Delete($marker)
    } else {
        [IO.File]::WriteAllText($marker, '')
    }
}

if ((Get-Module PSReadLine) -and $Host.Name -eq 'ConsoleHost' -and !$env:SSH_CONNECTION) {
    # PSReadLine distinguishes uppercase Alt+P from lowercase Alt+p.
    Set-PSReadLineKeyHandler -Chord 'Alt+P',("Alt+" + [char]0x0417) -BriefDescription ToggleWelcome -ScriptBlock {
        Switch-WorkstationWelcome
        # A session started with the banner disabled has no saved rows yet.
        if (![IO.File]::Exists((Join-Path $HOME '.config/wezterm/welcome.disabled')) -and
            (!$script:goldfishSubscription -or !(Get-EventSubscriber -SubscriptionId $script:goldfishSubscription -ErrorAction SilentlyContinue))) {
            [Console]::WriteLine()
            Show-WorkstationInfo
            [Microsoft.PowerShell.PSConsoleReadLine]::InvokePrompt()
        }
    }
}

# Terminal invokes Show-WorkstationInfo via startupActions only for the initial tab.
# A desktop launcher can also start pwsh directly without WT_SESSION.
if (!$env:WT_SESSION -and !$env:TERM_PROGRAM -and !$env:SSH_CONNECTION -and
    $Host.Name -eq 'ConsoleHost' -and ![Console]::IsOutputRedirected -and
    (Test-Command fastfetch) -and ![Environment]::GetCommandLineArgs().Where({
        $_ -in '-Command','-c','-EncodedCommand','-NonInteractive'
    }).Count) {
    Clear-Host
    Show-WorkstationInfo
}

$ompConfig = Join-Path $HOME ".config/powershell/druzh.omp.json"
if ($terminalRoles -and (Test-Path -LiteralPath "$terminalSync/prompt.omp.json")) {
    $ompConfig = "$terminalSync/prompt.omp.json"
}
if ((Test-Command oh-my-posh) -and (Test-Path -LiteralPath $ompConfig)) {
    oh-my-posh init pwsh --config $ompConfig | Invoke-Expression
}
