#Requires AutoHotkey v2.0
#SingleInstance Force
#UseHook true
if A_Args.Length && A_Args[1] = "--check"
    ExitApp
InstallMouseHook()
~LWin::FlowTap("LWin")
~RWin::FlowTap("RWin")
FlowTap(keyName) {
    Send "{Blind}{vkE8}"
    KeyWait keyName
    if A_PriorKey != keyName || GetKeyState("Ctrl","P") || GetKeyState("Alt","P") || GetKeyState("Shift","P")
        return
    SetTitleMatchMode 3
    if WinActive("Flow Launcher ahk_exe Flow.Launcher.exe")
        Send "{Esc}"
    else
        Run EnvGet("LOCALAPPDATA") "\FlowLauncher\Flow.Launcher.exe"
}