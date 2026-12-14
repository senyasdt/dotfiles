@echo off
setlocal
cd /d "%USERPROFILE%" || exit /b 1
echo HOMEPC - setup after a clean Windows 11 x64 install.
echo Read provision/windows/HOMEPC.md before continuing. Exit Flow Launcher.
echo Installs applications, desktop and an idle update check. No disk operations.
choice /M "Proceed with HOMEPC setup as current user"
if errorlevel 2 exit /b 1
where winget >nul 2>&1 || (echo Install Microsoft App Installer first. & goto fail)
set "PATH=%ProgramFiles%\Git\cmd;%ProgramFiles%\PowerShell\7;%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
where git.exe >nul 2>&1 || winget install -e --id Git.Git -s winget --accept-source-agreements --accept-package-agreements
where pwsh.exe >nul 2>&1 || winget install -e --id Microsoft.PowerShell -s winget --accept-source-agreements --accept-package-agreements
where chezmoi.exe >nul 2>&1 || winget install -e --id twpayne.chezmoi -s winget --accept-source-agreements --accept-package-agreements
for %%p in (git.exe pwsh.exe chezmoi.exe) do where %%p >nul 2>&1 || goto fail
set "src=%USERPROFILE%\.local\share\chezmoi"
if not exist "%src%\.git" git clone --branch master https://github.com/senyasdt/dotfiles.git "%src%" || goto fail
if not exist "%src%\.git" goto fail
git -C "%src%" remote get-url origin | findstr /x /i /l /c:"https://github.com/senyasdt/dotfiles.git" /c:"git@github.com:senyasdt/dotfiles.git" >nul || goto fail
git -C "%src%" branch --show-current | findstr /x master >nul || goto fail
git -C "%src%" status --porcelain | findstr . >nul && (echo Review local edits before setup. & goto fail)
pwsh.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%src%\provision\windows\HomePC.ps1" -Apply
if errorlevel 1 goto fail
echo Check HOMEPC.md for remaining manual steps. Sign out and back in.
pause
exit /b 0
:fail
echo Setup incomplete. Resolve errors and retry. Existing checkout is never reset.
pause
exit /b 1
