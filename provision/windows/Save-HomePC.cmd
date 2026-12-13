@echo off
setlocal
set "CHEZMOI_PROFILES=full,desktop,home-pc"
python -I -B "%~dp0home_pc.py" audit
if errorlevel 1 exit /b 1
python -I -B "%~dp0home_pc.py" save
exit /b %errorlevel%
