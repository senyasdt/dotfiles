#Requires AutoHotkey v2.0
#SingleInstance Force

:*:;shrug::¯\_(ツ)_/¯
:*:;ыркгп::¯\_(ツ)_/¯
:*:жыркгп::¯\_(ツ)_/¯

; Technical AltGr fallback. Only for the stock EN-US and Russian keyboard handles.
TechnicalStockLayout() {
    h := DllCall("GetForegroundWindow", "Ptr")
    if !h
        return 0
    tid := DllCall("GetWindowThreadProcessId", "Ptr", h, "Ptr", 0, "UInt")
    return DllCall("GetKeyboardLayout", "UInt", tid, "Ptr") & 0xFFFFFFFF
}
#HotIf TechnicalStockLayout() = 0x04190419 || TechnicalStockLayout() = 0x04090409
$>!SC002::SendText Chr(0x0021)
$>!SC003::SendText Chr(0x0040)
$>!SC004::SendText Chr(0x0023)
$>!SC005::SendText Chr(0x0024)
$>!SC006::SendText Chr(0x0025)
$>!SC007::SendText Chr(0x005e)
$>!SC008::SendText Chr(0x0026)
$>!SC009::SendText Chr(0x002a)
$>!SC00a::SendText Chr(0x0028)
$>!SC00b::SendText Chr(0x0029)
$>!SC00c::SendText Chr(0x002d)
$+>!SC00c::SendText Chr(0x005f)
$>!SC00d::SendText Chr(0x003d)
$+>!SC00d::SendText Chr(0x002b)
$>!SC01a::SendText Chr(0x005b)
$+>!SC01a::SendText Chr(0x007b)
$>!SC01b::SendText Chr(0x005d)
$+>!SC01b::SendText Chr(0x007d)
$>!SC027::SendText Chr(0x003b)
$+>!SC027::SendText Chr(0x003a)
$>!SC028::SendText Chr(0x0027)
$+>!SC028::SendText Chr(0x0022)
$>!SC029::SendText Chr(0x0060)
$+>!SC029::SendText Chr(0x007e)
$>!SC02b::SendText Chr(0x005c)
$+>!SC02b::SendText Chr(0x007c)
$>!SC033::SendText Chr(0x003c)
$>!SC034::SendText Chr(0x003e)
$>!SC035::SendText Chr(0x002f)
$+>!SC035::SendText Chr(0x003f)
$>!SC039::SendText Chr(0x0020)
$+>!SC039::SendText Chr(0x0020)
$SC034::SendText "."
$+SC034::SendText ","
$NumpadDot::SendText "."
#HotIf TechnicalStockLayout() = 0x04190419
$SC035::SendText Chr(GetKeyState("CapsLock", "T") ? 0x042E : 0x044E)
$+SC035::SendText Chr(GetKeyState("CapsLock", "T") ? 0x044E : 0x042E)
#HotIf
