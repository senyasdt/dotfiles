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

function Show-WorkstationInfo {
    if (!(Test-Command fastfetch)) { return }
    $art = Join-Path $HOME '.config/fastfetch/frieren.six'
    # A directly launched pwsh can be hosted by Terminal without WT_SESSION.
    $directConsole = $Host.Name -eq 'ConsoleHost' -and $Host.UI.SupportsVirtualTerminal -and
        !$env:TERM_PROGRAM -and !$env:SSH_CONNECTION -and !$env:ConEmuPID -and !$env:ANSICON
    if ((!$env:WT_SESSION -and !$directConsole) -or [Console]::IsOutputRedirected -or $env:TERM_PROGRAM -eq 'vscode' -or !(Test-Path -LiteralPath $art)) {
        fastfetch
        return
    }
    if ([Console]::WindowWidth -lt 68 -or [Console]::WindowHeight -lt 15) {
        fastfetch --logo-type none
        return
    }
    # Fastfetch fills the left margin with spaces. Paint only after those writes.
    # The managed config emits 13 rows including the trailing two blank rows.
    fastfetch --logo-type data --logo ' ' --logo-padding-top 0 --logo-padding-right 27
    if ($LASTEXITCODE -ne 0) { return }
    $esc = [char]27
    $image = [IO.File]::ReadAllText($art)
    [Console]::Write("${esc}7${esc}[12A${esc}[5G$image${esc}8")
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
