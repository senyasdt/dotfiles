using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;

internal static class DesktopBridge {
    static readonly string Root=AppDomain.CurrentDomain.BaseDirectory;
    static readonly string Home=Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
    static readonly string Data=Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
    static readonly JavaScriptSerializer Json=new JavaScriptSerializer();
    static readonly string EventName=@"Local\Druzh.CatppuccinDesktop.Stop";
    static readonly string Runtime=Path.Combine(Root,"runtime");
    static string LeopardRoot {get{return Path.Combine(Path.GetDirectoryName(Root.TrimEnd(Path.DirectorySeparatorChar)),"leopardwm-test");}}
    static bool LeopardSelected {get{
        string selection=Path.Combine(LeopardRoot,@"runtime\selection.json");
        if(File.Exists(selection))return Get(Read(selection),"enabled","")=="True";
        var desktop=Read(Path.Combine(Path.GetDirectoryName(LeopardRoot),"desktop.json"));
        string preferred=Get(desktop,"windowManager",Get(Read(Path.Combine(LeopardRoot,"settings.json")),"defaultManager","Komorebi"));
        return File.Exists(Path.Combine(LeopardRoot,@"runtime\release.json"))&&preferred=="Leopard";
    }}
    static string LeopardCli {get{var release=Read(Path.Combine(LeopardRoot,@"runtime\release.json"));return Path.Combine(LeopardRoot,"runtime",Get(release,"directory","missing"),"lwm.exe");}}
    static KomorebiFeed komorebi;
    static DateTime nextTaskbarCheck=DateTime.MinValue,nextProcessCheck=DateTime.MinValue;
    static HashSet<uint> yasbIds=new HashSet<uint>();
    static DateTime lastYasbSeen=DateTime.MinValue;
    static readonly int Session=Process.GetCurrentProcess().SessionId;
    static string LauncherRoot { get { var settings=Read(Path.Combine(Root,"settings.json")); string configured=Get(settings,"scriptLauncherRoot",""); if(configured.Length>0)configured=Environment.ExpandEnvironmentVariables(configured);if(File.Exists(Path.Combine(configured,"ScriptLauncher.exe")))return configured;return Path.Combine(Home,@".config\desktop-customization\script-launcher"); } }
    [StructLayout(LayoutKind.Sequential)] struct Rect {public int Left,Top,Right,Bottom;public Rectangle Value {get {return Rectangle.FromLTRB(Left,Top,Right,Bottom);}}}
    [StructLayout(LayoutKind.Sequential)] struct Point {public int X,Y;}
    delegate bool EnumProc(IntPtr hwnd,IntPtr data);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc callback,IntPtr data);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr hwnd,out Rect rect);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd,out uint pid);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr hwnd,StringBuilder text,int count);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr hwnd,StringBuilder text,int count);
    [DllImport("user32.dll",EntryPoint="GetWindowLongW")] static extern int GetWindowLong(IntPtr hwnd,int index);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr hwnd,int command);
    [DllImport("user32.dll")] static extern bool GetCursorPos(out Point point);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern short GetAsyncKeyState(int key);
    [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr hwnd,int attr,out int value,int size);
    static Dictionary<string,object> Read(string path) {try {using(var stream=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))using(var reader=new StreamReader(stream,Encoding.UTF8))return Json.DeserializeObject(reader.ReadToEnd()) as Dictionary<string,object>??new Dictionary<string,object>();}catch{return new Dictionary<string,object>();}}
    static string Get(Dictionary<string,object> d,string k,string fallback) {object v;return d.TryGetValue(k,out v)&&v!=null?Convert.ToString(v):fallback;}
    static object[] Items(Dictionary<string,object> d,string k){object v;return d.TryGetValue(k,out v)?v as object[]??new object[0]:new object[0];}
    static void Output(object value){byte[] bytes=Encoding.UTF8.GetBytes(Json.Serialize(value));using(var output=Console.OpenStandardOutput()){output.Write(bytes,0,bytes.Length);output.Flush();}}
    static string Quote(string value){return "\""+value.Replace("\"","")+"\"";}
    static void Run(string file,string args){Process.Start(new ProcessStartInfo(file,args){UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden});}
    static void Command(string operation,string path=null){Run(Path.Combine(LauncherRoot,"ScriptLauncher.exe"),operation+(path==null?"":" "+Quote(path)));}
    static readonly string[][] Services={
        new[]{"","Запустить помощники","StartAll"},new[]{"","Остановить помощники","StopAll"},new[]{"","Перезапустить помощники","RestartAll"},
        new[]{"","Восстановить отрисовку ChatGPT","ChatGPTRender"},
        new[]{"Менеджер окон","Запустить","WmStart"},new[]{"Менеджер окон","Остановить","WmStop"},new[]{"Менеджер окон","Перезапустить","WmRestart"},
        new[]{"Менеджер окон","Включить LeopardWM","WmLeopard"},new[]{"Менеджер окон","Переключиться на komorebi","WmKomorebi"},new[]{"Менеджер окон","Обзор пространств LeopardWM","LeopardOverview"},
        new[]{"AHK","Включить все скрипты","AhkEnable"},new[]{"AHK","Выключить все скрипты","AhkDisable"},new[]{"AHK","Перезапустить разрешённые","AhkRestart"},new[]{"AHK","Возобновить после общей паузы","AhkResume"},
        new[]{"Vial helper","Запустить","VialStart"},new[]{"Vial helper","Остановить","VialStop"},new[]{"Vial helper","Перезапустить","VialRestart"},
        new[]{"ZMK helper","Запустить","ZmkStart"},new[]{"ZMK helper","Остановить","ZmkStop"},new[]{"ZMK helper","Перезапустить","ZmkRestart"},
        new[]{"","Открыть Vial безопасно…","OpenVial"}
    };
    static IEnumerable<string[]> MenuServices(){
        bool leopard=LeopardSelected;
        foreach(var row in Services){
            if((leopard&&row[2]=="WmLeopard")||(!leopard&&(row[2]=="WmKomorebi"||row[2]=="LeopardOverview")))continue;
            yield return new[]{row[0]=="Менеджер окон"?(leopard?"LeopardWM":"Komorebi"):row[0],row[1],row[2]};
        }
    }
    static void Service(string action){if(!Services.Any(s=>s[2]==action))throw new ArgumentException("Unknown helper action");Run("powershell.exe","-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "+Quote(Path.Combine(Root,"Services.ps1"))+" -Action "+action+" -Notify");}
    static void Open(string target){Process.Start(new ProcessStartInfo(target){UseShellExecute=true});}
    static Dictionary<string,object> State(string kind){
        if(kind=="leopard")return LeopardState();
        if(kind=="ahk"){
            var s=Read(Path.Combine(LauncherRoot,@"runtime\status.json"));var mode=Get(s,"mode","offline");var scripts=Items(s,"scripts").Select(v=>v as Dictionary<string,object>).Where(v=>v!=null).ToArray();
            bool on=Get(s,"globalEnabled",Get(s,"suspended","False")=="True"?"False":scripts.Any(v=>Get(v,"enabled","False")=="True").ToString())=="True";
            string detail=on?"Запуск скриптов разрешён.":"Скрипты выключены.";
            if(on&&mode=="blocked")detail+="\nИгра: скрипты временно заблокированы.";
            else if(on&&mode=="waiting")detail+="\nОжидание безопасного возобновления после игры.";
            else if(mode=="error"||mode=="offline"||mode=="stopped")detail+="\nПроверь менеджер скриптов в ↻ → AHK.";
            return new Dictionary<string,object>{{"label",on?"AHK ON":"AHK OFF"},{"tooltip",detail+"\nЛКМ: включить/выключить все · ПКМ: выключить все\nОтдельные скрипты и отладка: ↻ → AHK"}};
        }
        string folder=kind=="vial"?"vial-helper":"zmk-yasb";var state=Read(Path.Combine(Data,folder+@"\state.json"));
        string prefix=kind=="vial"?"VIAL":"ZMK";string label=Get(state,"label","OFF");
        return new Dictionary<string,object>{{"label",prefix+" · "+label},{"tooltip",Get(state,"tooltip",Get(state,"effective","Нет подключения"))+(kind=="zmk"?"\nБатареи: "+Get(state,"battery_halves","—"):"\nЛКМ: раскладка и подписи AHK")}};
    }
    static Dictionary<string,object> LeopardState(){
        try{
            if(!LeopardSelected)throw new IOException("LeopardWM не выбран");
            using(var p=new Process()){
                p.StartInfo=new ProcessStartInfo(LeopardCli,"query workspaces"){UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8};
                p.Start();var output=p.StandardOutput.ReadToEndAsync();var error=p.StandardError.ReadToEndAsync();
                if(!p.WaitForExit(1800)){try{p.Kill();}catch{}throw new IOException("LeopardWM не отвечает");}
                if(p.ExitCode!=0)throw new IOException("LeopardWM недоступен");
                return LeopardSnapshot(output.Result);
            }
        }catch{return new Dictionary<string,object>{{"label","LWM · OFF"},{"tooltip","LeopardWM недоступен. ПКМ → LeopardWM → Перезапустить или переключиться на komorebi."}};}
    }
    internal static Dictionary<string,object> LeopardSnapshot(string text){
        var frames=text.Split(new[]{'\r','\n'},StringSplitOptions.RemoveEmptyEntries).Select(s=>Json.DeserializeObject(s) as Dictionary<string,object>).ToArray();
        if(frames.Length<2||frames.Any(f=>f==null)||Get(frames[0],"type","")!="workspace_snapshot_begin"||Get(frames[frames.Length-1],"type","")!="workspace_snapshot_end"||Get(frames[0],"revision","")!=Get(frames[frames.Length-1],"revision",""))throw new IOException("Incomplete workspace snapshot");
        var records=frames.Where(f=>Get(f,"type","")=="workspace_snapshot_chunk").SelectMany(f=>Items(f,"records")).Select(r=>r as Dictionary<string,object>).Where(r=>r!=null).ToArray();
        var displays=records.Where(r=>Get(r,"kind","")=="monitor").ToArray();if(displays.Length!=1)throw new IOException("Trial requires one monitor");
        int active=Convert.ToInt32(Get(displays[0],"active_workspace_index","-1"));if(active<0||active>8)throw new IOException("Invalid active workspace");
        int count=records.Count(r=>Get(r,"kind","")=="window"&&Get(r,"workspace_index","")==active.ToString());
        return new Dictionary<string,object>{{"label","LWM · "+(active+1)},{"tooltip","Пространство "+(active+1)+" · окон: "+count+"\nAlt+1…9: пространства · Alt+колесо: окна\nЛКМ: обзор пространств · ПКМ: переключить менеджер"}};
    }
    static ToolStripMenuItem Item(string text,Action action){var item=new ToolStripMenuItem(text);item.Click+=delegate{try{action();}catch(Exception e){MessageBox.Show(e.Message,"Catppuccin");}};return item;}
    static bool InsideMenu(ToolStripDropDown menu,System.Drawing.Point cursor){
        if(menu.Visible&&menu.Bounds.Contains(cursor))return true;
        foreach(ToolStripItem item in menu.Items){var child=item as ToolStripMenuItem;if(child!=null&&child.HasDropDownItems&&child.DropDown.Visible&&InsideMenu(child.DropDown,cursor))return true;}
        return false;
    }
    sealed class ColdMenuColors : ProfessionalColorTable {
        public ColdMenuColors(){UseSystemColors=false;}
        public override Color ToolStripDropDownBackground {get{return Color.FromArgb(32,34,39);}}
        public override Color MenuBorder {get{return Color.FromArgb(75,81,92);}}
        public override Color MenuItemBorder {get{return Color.FromArgb(139,150,166);}}
        public override Color MenuItemSelected {get{return Color.FromArgb(52,56,64);}}
        public override Color MenuItemSelectedGradientBegin {get{return MenuItemSelected;}}
        public override Color MenuItemSelectedGradientEnd {get{return MenuItemSelected;}}
        public override Color MenuItemPressedGradientBegin {get{return MenuItemSelected;}}
        public override Color MenuItemPressedGradientMiddle {get{return MenuItemSelected;}}
        public override Color MenuItemPressedGradientEnd {get{return MenuItemSelected;}}
        public override Color SeparatorDark {get{return Color.FromArgb(75,81,92);}}
        public override Color SeparatorLight {get{return ToolStripDropDownBackground;}}
    }
    static void Menu(string kind){
        Application.EnableVisualStyles();var menu=new ContextMenuStrip{BackColor=Color.FromArgb(32,34,39),ForeColor=Color.FromArgb(214,217,223),ShowImageMargin=false,Opacity=0.94,Font=new Font("Segoe UI",10)};
        menu.Renderer=new ToolStripProfessionalRenderer(new ColdMenuColors());
        if(kind=="ahk"){
            var state=Read(Path.Combine(LauncherRoot,@"runtime\status.json"));
            foreach(var v in Items(state,"scripts")){var s=v as Dictionary<string,object>;if(s==null)continue;string path=Get(s,"path","");var item=Item(Get(s,"name","")+" · "+Get(s,"mode","?"),()=>Command("--toggle",path));item.Checked=Get(s,"enabled","False")=="True";menu.Items.Add(item);}
            menu.Items.Add(new ToolStripSeparator());menu.Items.Add(Item("Включить все",()=>Service("AhkEnable")));menu.Items.Add(Item("Выключить все",()=>Service("AhkDisable")));menu.Items.Add(Item("Перезапустить разрешённые",()=>Service("AhkRestart")));menu.Items.Add(Item("Возобновить после общей паузы",()=>Service("AhkResume")));menu.Items.Add(Item("Настроить правила…",()=>Open(Path.Combine(LauncherRoot,"config.json"))));
        }else if(kind=="services"){
            var groups=new Dictionary<string,ToolStripMenuItem>();
            foreach(var row in MenuServices()){string action=row[2];var item=Item(row[1],()=>Service(action));if(action=="ChatGPTRender")item.ToolTipText="Пересоздаёт графический слой; окно и чат остаются открыты.";if(row[0].Length==0){menu.Items.Add(item);continue;}ToolStripMenuItem group;if(!groups.TryGetValue(row[0],out group)){group=new ToolStripMenuItem(row[0]);groups.Add(row[0],group);menu.Items.Add(group);}group.DropDownItems.Add(item);}
            groups["AHK"].DropDownItems.Add(new ToolStripSeparator());groups["AHK"].DropDownItems.Add(Item("Отдельные скрипты и правила…",()=>Run(Path.Combine(Root,"DesktopBridge.exe"),"--menu ahk")));
        }else{
            menu.Items.Add(Item("Библиотека Windows",()=>Run("explorer.exe","shell:AppsFolder")));
            menu.Items.Add(Item("Настройки Windows",()=>Open("ms-settings:")));
        }
        // YASB's bar does not activate itself. Its child popup can therefore lack
        // WinForms' usual owner activation; AutoClose alone misses outside clicks.
        // This timer exists only for the lifetime of this popup, without a hook.
        menu.AutoClose=true;
        var before=GetForegroundWindow();uint own=(uint)Process.GetCurrentProcess().Id;
        bool priorLeft=(GetAsyncKeyState(1)&0x8000)!=0,priorRight=(GetAsyncKeyState(2)&0x8000)!=0;
        GetAsyncKeyState(27); // clear an Escape press from before this popup
        using(var dismiss=new System.Windows.Forms.Timer{Interval=30}){
            dismiss.Tick+=delegate{
                int leftState=GetAsyncKeyState(1),rightState=GetAsyncKeyState(2);
                bool left=(leftState&0x8000)!=0,right=(rightState&0x8000)!=0;
                // Also latch a complete quick click between timer ticks.
                bool outside=((leftState&1)!=0||(rightState&1)!=0||(left&&!priorLeft)||(right&&!priorRight))&&!InsideMenu(menu,Cursor.Position);
                priorLeft=left;priorRight=right;
                IntPtr foreground=GetForegroundWindow();uint pid;GetWindowThreadProcessId(foreground,out pid);
                bool changed=foreground!=IntPtr.Zero&&foreground!=before&&pid!=own;
                if((GetAsyncKeyState(27)&0x8001)!=0||outside||changed)menu.Close(ToolStripDropDownCloseReason.AppClicked);
            };
            menu.Closed+=delegate{dismiss.Stop();Application.ExitThread();};
            menu.Show(Cursor.Position);menu.Focus();dismiss.Start();Application.Run();
        }
        menu.Dispose();
    }
    static bool Allowed(string process){return !new[]{"yasb","DesktopBridge","Dock_64","dock","ScreenRound","FinderWidgets","SearchHost","StartMenuExperienceHost","ShellExperienceHost","TextInputHost","LockApp"}.Contains(process,StringComparer.OrdinalIgnoreCase);}
    internal static bool IsDockGeometry(Rectangle r,Rectangle screen){return r.Bottom>screen.Top+screen.Height*0.7&&r.Height<=100&&r.Width>20;}
    internal static bool AtDockEdge(int x,int y,Rectangle screen){return x>=screen.Left&&x<screen.Right&&y>=screen.Bottom-3&&y<screen.Bottom;}
    internal static bool DockPopup(string windowClass,bool visible,bool cloaked,Rectangle popup,Rectangle dock){
        // Native shell property sheets can belong to YASB too. Only an actual
        // Qt popup adjacent to this dock should keep it open; top-bar cards and
        // unrelated dialogs must not pin the bottom bar across the desktop.
        return visible&&!cloaked&&windowClass.StartsWith("Qt",StringComparison.Ordinal)&&popup.Height>120&&Rectangle.Inflate(dock,16,16).IntersectsWith(popup);
    }
    static bool TestDockPopup(){
        var dock=new Rectangle(900,1366,600,64);var preview=new Rectangle(1000,1100,280,264);
        if(!DockPopup("Qt6102QWindowToolSaveBits",true,false,preview,dock))return false;
        if(DockPopup("#32770",true,false,new Rectangle(1315,898,419,534),dock))return false;
        if(DockPopup("Qt6102QWindowToolSaveBits",false,false,preview,dock)||DockPopup("Qt6102QWindowToolSaveBits",true,true,preview,dock))return false;
        if(DockPopup("Qt6102QWindowToolSaveBits",true,false,new Rectangle(1000,50,280,300),dock))return false;
        if(DockPopup("Qt6102QWindowToolSaveBits",true,false,new Rectangle(1700,1100,280,264),dock))return false;
        return true;
    }
    // Clip the native input and display region together. Qt keeps the window exposed
    // and can lay out and repaint new buttons while the dock is out of sight.
    [DllImport("user32.dll")] static extern int GetWindowRgnBox(IntPtr hwnd, out Rect bounds);
    [DllImport("user32.dll")] static extern int SetWindowRgn(IntPtr hwnd, IntPtr region, bool redraw);
    [DllImport("gdi32.dll")] static extern IntPtr CreateRectRgn(int left, int top, int right, int bottom);
    [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr obj);
    static readonly Dictionary<IntPtr, uint> clippedDocks = new Dictionary<IntPtr, uint>();

    static bool IsClipped(IntPtr hwnd) {
        Rect bounds;
        return GetWindowRgnBox(hwnd, out bounds) == 1; // NULLREGION
    }
    static bool DockVisible(IntPtr hwnd) {
        return IsWindowVisible(hwnd) && !IsClipped(hwnd);
    }
    static void DockVisibility(IntPtr hwnd, bool show) {
        if (show) {
            if (IsClipped(hwnd) && SetWindowRgn(hwnd, IntPtr.Zero, true) == 0) return;
            clippedDocks.Remove(hwnd);
            return;
        }
        if (IsClipped(hwnd)) return;
        uint owner;
        GetWindowThreadProcessId(hwnd, out owner);
        var empty = CreateRectRgn(0, 0, 0, 0);
        if (empty == IntPtr.Zero) return;
        if (SetWindowRgn(hwnd, empty, true) != 0) clippedDocks[hwnd] = owner;
        else DeleteObject(empty); // Windows takes ownership only on success.
    }
    static void RestoreDockRegions() {
        foreach (var entry in clippedDocks.ToArray()) {
            uint current;
            GetWindowThreadProcessId(entry.Key, out current);
            if (current == entry.Value) DockVisibility(entry.Key, true);
        }
        clippedDocks.Clear();
    }
    static bool TestDockRegion() {
        using (var form = new Form()) {
            form.ShowInTaskbar = false;
            form.Opacity = 0;
            form.Show();
            var hwnd = form.Handle;
            DockVisibility(hwnd, false);
            if (DockVisible(hwnd) || !IsWindowVisible(hwnd)) return false;
            form.Width += 48;
            DockVisibility(hwnd, true);
            return DockVisible(hwnd) && !IsClipped(hwnd);
        }
    }
    internal static bool DockShouldShow(bool overlapsDock,bool atEdge,bool hover,bool popup,bool fullscreen){return !fullscreen&&(!overlapsDock||atEdge||hover||popup);}
    static void NativeTaskbar(bool show){if(!show&&DateTime.UtcNow<nextTaskbarCheck)return;nextTaskbarCheck=DateTime.UtcNow.AddSeconds(2);EnumWindows(delegate(IntPtr hwnd,IntPtr x){var cls=new StringBuilder(128);GetClassName(hwnd,cls,cls.Capacity);if(cls.ToString()=="Shell_TrayWnd"||cls.ToString()=="Shell_SecondaryTrayWnd") {uint pid;GetWindowThreadProcessId(hwnd,out pid);try{using(var p=Process.GetProcessById((int)pid)){if(p.ProcessName=="explorer"&&IsWindowVisible(hwnd)!=show)ShowWindow(hwnd,show?4:0);}}catch{}}return true;},IntPtr.Zero);}
    internal static bool ShouldRestoreTaskbar(bool yasbRunning,DateTime lastSeen,DateTime now){return !yasbRunning&&now-lastSeen>=TimeSpan.FromSeconds(8);}
    static void Tick(){
        if(DateTime.UtcNow>=nextProcessCheck){var next=new HashSet<uint>();foreach(var p in Process.GetProcessesByName("yasb")){using(p){if(p.SessionId==Session)next.Add((uint)p.Id);}}yasbIds=next;nextProcessCheck=DateTime.UtcNow.AddSeconds(2);}
        var ids=yasbIds;int session=Session;
        if(ids.Count==0){if(ShouldRestoreTaskbar(false,lastYasbSeen,DateTime.UtcNow))NativeTaskbar(true);return;}
        lastYasbSeen=DateTime.UtcNow;
        var windows = new List<KeyValuePair<string, Rectangle>>();
        var overlappingApps = new HashSet<string>();
        Rectangle? fullscreenBounds = null;
        var docks=new List<Tuple<IntPtr,Rectangle>>();var popups=new List<Tuple<string,bool,bool,Rectangle>>();var occupants=new HashSet<string>();bool occupied=false,popup=false,fullscreen=false;Point cursor;GetCursorPos(out cursor);IntPtr fg=GetForegroundWindow();
        EnumWindows(delegate(IntPtr hwnd,IntPtr data){
            uint id;GetWindowThreadProcessId(hwnd,out id);bool own=ids.Contains(id);
            if(!own&&(!IsWindowVisible(hwnd)||IsIconic(hwnd)))return true;
            Rect r;if(!GetWindowRect(hwnd,out r)||r.Right-r.Left<10||r.Bottom-r.Top<10)return true;var screen=Screen.FromRectangle(r.Value).Bounds;
            var title=new StringBuilder(512);GetWindowText(hwnd,title,title.Capacity);if(ids.Contains(id)){
                if(title.ToString()=="YasbBar"&&IsDockGeometry(r.Value,screen))docks.Add(Tuple.Create(hwnd,r.Value));
                else if(title.ToString()!="YasbBar"&&IsWindowVisible(hwnd)&&r.Bottom-r.Top>120){
                    var type=new StringBuilder(128);GetClassName(hwnd,type,type.Capacity);int popupCloaked;
                    bool hidden=DwmGetWindowAttribute(hwnd,14,out popupCloaked,4)==0&&popupCloaked!=0;
                    popups.Add(Tuple.Create(type.ToString(),true,hidden,r.Value));
                }return true;
            }
            if(!IsWindowVisible(hwnd)||IsIconic(hwnd)||title.Length==0)return true;
            var cls=new StringBuilder(128);GetClassName(hwnd,cls,cls.Capacity);if(new[]{"Progman","WorkerW","Shell_TrayWnd","Shell_SecondaryTrayWnd"}.Contains(cls.ToString()))return true;
            int cloaked;if(DwmGetWindowAttribute(hwnd,14,out cloaked,4)==0&&cloaked!=0)return true;
            if(!r.Value.IntersectsWith(screen))return true;
            try{using(var p=Process.GetProcessById((int)id)){if(p.SessionId!=session||!Allowed(p.ProcessName))return true;occupants.Add(p.ProcessName);windows.Add(new KeyValuePair<string, Rectangle>(p.ProcessName,r.Value));}}
            catch{return true;}
            occupied=true;
            if(hwnd==fg&&r.Left<=screen.Left+2&&r.Top<=screen.Top+2&&r.Right>=screen.Right-2&&r.Bottom>=screen.Bottom-2){fullscreen=true;fullscreenBounds=r.Value;}
            return true;
        },IntPtr.Zero);
        NativeTaskbar(false);
        bool? managed=null;
        foreach (var dock in docks) {
            var bounds = dock.Item2;
            var display = Screen.FromRectangle(bounds);
            managed = komorebi == null ? null : komorebi.ForScreen(display.DeviceName);
            var covering = windows.Where(w => bounds.IntersectsWith(w.Value)).Select(w => w.Key).ToArray();
            overlappingApps.UnionWith(covering);
            bool edge = AtDockEdge(cursor.X, cursor.Y, display.Bounds);
            bool hover = DockVisible(dock.Item1) && Rectangle.Inflate(bounds, 12, 12).Contains(cursor.X, cursor.Y);
            bool dockPopup = popups.Any(p => DockPopup(p.Item1, p.Item2, p.Item3, p.Item4, bounds));
            bool fullscreenHere = fullscreenBounds.HasValue && bounds.IntersectsWith(fullscreenBounds.Value);
            popup |= dockPopup;
            bool show = DockShouldShow(covering.Length > 0, edge, hover, dockPopup, fullscreenHere);
            if (show == IsClipped(dock.Item1)) DockVisibility(dock.Item1, show);
        }
        string state=Json.Serialize(new{mode="active",overlappingApps=overlappingApps.OrderBy(x=>x).ToArray(),occupied=occupied,managedWorkspaceOccupied=managed,occupants=occupants.OrderBy(x=>x).ToArray(),fullscreen=fullscreen,popup=popup,docks=docks.Count,docksVisible=docks.Count(d=>DockVisible(d.Item1))});if(state!=lastState||DateTime.UtcNow-lastWrite>TimeSpan.FromSeconds(10)){File.WriteAllText(Path.Combine(Runtime,"dock-status.json"),state,new UTF8Encoding(false));lastState=state;lastWrite=DateTime.UtcNow;}
    }
    static string lastState="";static DateTime lastWrite=DateTime.MinValue;
    [STAThread] static int Main(string[] args){
        try{
            if(args.Length>0&&args[0]=="--read"){Output(State(args.Length>1?args[1]:"ahk"));return 0;}
            if(args.Length>0&&args[0]=="--menu"){Menu(args.Length>1?args[1]:"main");return 0;}
            if(args.Length>0&&args[0]=="--service"){Service(args.Length>1?args[1]:"RestartAll");return 0;}
            if(args.Length>0&&args[0]=="--list-services"){Output(MenuServices().Select(s=>new{group=s[0],label=s[1],action=s[2]}).ToArray());return 0;}
            if(args.Length>0&&args[0]=="--stop"){try{using(var e=EventWaitHandle.OpenExisting(EventName))e.Set();}catch(WaitHandleCannotBeOpenedException){}return 0;}
            if(args.Length>0&&args[0]=="--show-taskbar"){NativeTaskbar(true);return 0;}
            if(args.Length>0&&args[0]=="--test-scroll-hook")return ScrollingMouseNavigation.TestHook()?0:7;
            if(args.Length>0&&args[0]=="--test-motion")return TestDockRegion()?0:5;
            if(args.Length>0&&(args[0]=="--test-dock-popup"||args[0]=="--test")){if(!TestDockPopup())return 8;if(args[0]=="--test-dock-popup")return 0;}
            if(args.Length>0&&args[0]=="--test"){if(!ScrollingMouseNavigation.SelfTest()||!KomorebiFeed.TestScrollContext())return 6;var bounds=new Rectangle(0,0,2560,1440);if(!IsDockGeometry(new Rectangle(1245,1366,70,64),bounds)||IsDockGeometry(new Rectangle(0,0,2560,40),bounds)||IsDockGeometry(new Rectangle(0,1300,10,64),bounds)||IsDockGeometry(new Rectangle(0,1100,300,300),bounds))return 3;if(!AtDockEdge(0,1439,bounds)||!AtDockEdge(2559,1439,bounds)||AtDockEdge(1280,1400,bounds)||AtDockEdge(-1,1439,bounds)||AtDockEdge(2560,1439,bounds))return 4;var now=new DateTime(2026,10,24,0,0,10,DateTimeKind.Utc);if(ShouldRestoreTaskbar(true,now.AddSeconds(-20),now)||ShouldRestoreTaskbar(false,now.AddSeconds(-2),now)||!ShouldRestoreTaskbar(false,now.AddSeconds(-8),now)||!ShouldRestoreTaskbar(false,DateTime.MinValue,now))return 2;if(!DockShouldShow(false,false,false,false,false)||DockShouldShow(true,false,false,false,false)||!DockShouldShow(true,true,false,false,false)||DockShouldShow(false,true,true,true,true))return 1;return 0;}
            bool created;using(var mutex=new Mutex(true,@"Local\Druzh.CatppuccinDesktop",out created)){if(!created)return 0;Directory.CreateDirectory(Runtime);Application.EnableVisualStyles();using(var stop=new EventWaitHandle(false,EventResetMode.ManualReset,EventName)){
                komorebi=LeopardSelected?null:new KomorebiFeed(Path.Combine(Home,@"scoop\apps\komorebi\current\komorebic.exe"));
                try{using(var mouse=komorebi==null?null:new ScrollingMouseNavigation(Path.Combine(Home,@"scoop\apps\komorebi\current\komorebic.exe"),komorebi.ScrollingContext,Path.Combine(LauncherRoot,@"runtime\status.json"),Runtime)){int n=0;while(!stop.WaitOne(400)){try{Tick();}catch(Exception e){if(n++%20==0){string log=Path.Combine(Runtime,"bridge.log");if(File.Exists(log)&&new FileInfo(log).Length>262144)File.WriteAllText(log,"");File.AppendAllText(log,DateTime.Now.ToString("o")+" "+e.Message+"\n");}}}}}
                finally{RestoreDockRegions();if(komorebi!=null)komorebi.Dispose();NativeTaskbar(true);}
            }mutex.ReleaseMutex();}return 0;
        }catch(Exception e){try{Directory.CreateDirectory(Runtime);File.AppendAllText(Path.Combine(Runtime,"bridge.log"),e.ToString()+"\n");}catch{}return 1;}
    }
}
