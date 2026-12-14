using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Flow.Launcher.Plugin;

namespace PersonalAppLibrary;

public sealed class LibraryPlugin : IPlugin, IDisposable
{
    private readonly string catalog = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".config", "yasb", "launchpad", "apps.json");
    private readonly Dictionary<string, ImageSource> images = new(StringComparer.OrdinalIgnoreCase);
    private List<Entry> apps = new();
    private IPublicAPI api;
    private Window window;
    private TextBox query;
    private StackPanel host;
    private StackPanel panel;
    private WrapPanel tiles;
    private ScrollViewer scroll;
    private FrameworkElement history, contextMenu;
    private DateTime loaded;
    private string group;
    private bool disposed;
    public sealed class Entry
    {
        public string title { get; set; } = "";
        public string group { get; set; } = "";
        public string path { get; set; } = "";
        public string icon { get; set; } = "";
    }

    public List<Result> Query(Query query) => new();
    public void Init(PluginInitContext context)
    {
        api = context.API;
        Application.Current.Dispatcher.BeginInvoke(DispatcherPriority.Loaded, new Action(Attach));
    }
    private void Attach()
    {
        if (disposed || panel != null) return;
        window = Application.Current.MainWindow;
        query = window?.FindName("QueryTextBox") as TextBox;
        host = (window?.FindName("QueryBoxArea") as FrameworkElement)?.Parent as StackPanel;
        if (query == null || host == null) { api.LogError(nameof(LibraryPlugin), "Cannot locate the Flow search window.", nameof(Attach)); return; }

        panel = new StackPanel { Margin = new Thickness(12, 12, 12, 10), Visibility = Visibility.Collapsed };
        AutomationProperties.SetName(panel, "Библиотека приложений");
        host.Children.Insert(host.Children.IndexOf((UIElement)window.FindName("QueryBoxArea")) + 1, panel);
        history = window.FindName("History") as FrameworkElement;
        contextMenu = window.FindName("ResultContextMenu") as FrameworkElement;
        if (history != null) history.IsVisibleChanged += SecondaryChanged;
        if (contextMenu != null) contextMenu.IsVisibleChanged += SecondaryChanged;
        query.TextChanged += QueryChanged;
        window.IsVisibleChanged += WindowChanged; window.Activated += Activated;
        window.PreviewKeyDown += OnKey;
        Update();
    }
    private void SecondaryChanged(object s, DependencyPropertyChangedEventArgs e) => Update();
    private void QueryChanged(object s, TextChangedEventArgs e) { if (query.Text.Length != 0) group = null; Update(); }
    private bool pending;
    private string drawnGroup;
    private void Activated(object sender, EventArgs e) {
        if (pending || disposed) return;
        pending = true;
        window.Dispatcher.BeginInvoke(DispatcherPriority.ContextIdle, new Action(() => {
            pending = false;
            if (!disposed && window.IsVisible) Update();
        }));
    }
    private void WindowChanged(object sender, DependencyPropertyChangedEventArgs e) {
        if (!window.IsVisible) { group = null; return; }
        Update();
        Activated(sender, EventArgs.Empty);
    }
    private void Update()
    {
        if (panel == null) return;
        if (!window.IsVisible || disposed) return; bool show = query.Text.Length == 0 && history?.IsVisible != true && contextMenu?.IsVisible != true;
        panel.Visibility = show ? Visibility.Visible : Visibility.Collapsed;
        if (!show) return;
        try {
            var modified = File.GetLastWriteTimeUtc(catalog);
            if (modified != loaded || tiles == null) {
                using var f = new FileStream(catalog, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
                var entries = JsonSerializer.Deserialize<List<Entry>>(f);
                if (entries == null) return;
                apps = entries.Where(a => !string.IsNullOrWhiteSpace(a.title) && !string.IsNullOrWhiteSpace(a.path)).ToList();
                loaded = modified; tiles = null;
            }
            if (tiles == null || drawnGroup != group) Draw(); else if (!window.IsActive) scroll?.ScrollToTop();
        } catch (Exception ex) {
            api.LogException(nameof(LibraryPlugin), "Could not read YASB's application catalog", ex, nameof(Update));
            if (tiles == null) { panel.Children.Clear(); panel.Children.Add(new TextBlock { Text = "Каталог YASB недоступен", Foreground = query.Foreground }); }
        }
    }
    private void OnKey(object sender, KeyEventArgs e)
    {
        if (panel.Visibility == Visibility.Visible && group != null && (e.Key == Key.Escape || (e.Key == Key.Back && query.Text.Length == 0))) {
            e.Handled = true; OpenGroup(null);
        }
    }
    private void OpenGroup(string name) { group = name; Draw(); query.Focus(); }
    private void Draw()
    {
        drawnGroup = group; panel.Children.Clear();
        if (group != null) {
            var back = new Button { Content = "‹   " + group, HorizontalAlignment = HorizontalAlignment.Left, Foreground = query.Foreground, FontSize = 15, Padding = new Thickness(12, 6, 14, 6), Margin = new Thickness(3, 0, 3, 9), FocusVisualStyle = null, Cursor = Cursors.Hand, Style = TileStyle() };
            AutomationProperties.SetName(back,"Назад из папки " + group); back.Click += (_,_) => OpenGroup(null); panel.Children.Add(back);
        }
        tiles = new WrapPanel { HorizontalAlignment = HorizontalAlignment.Center };
        scroll = new ScrollViewer { Content = tiles, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled, MaxHeight = Math.Min(394, SystemParameters.WorkArea.Height * 0.46), Focusable = false };
        panel.Children.Add(scroll);
        var folders = new HashSet<string>(StringComparer.CurrentCultureIgnoreCase);
        foreach (var app in apps) {
            if (group != null) { if (app.group == group) AddTile(app.title, AppImage(app,40), () => Launch(app)); continue; }
            if (string.IsNullOrWhiteSpace(app.group)) AddTile(app.title, AppImage(app,40), () => Launch(app));
            else if (folders.Add(app.group)) {
                var name = app.group;
                var previews = apps.Where(a=>a.group == name).Take(4);
                var mosaic = new System.Windows.Controls.Primitives.UniformGrid { Rows = 2, Columns = 2, Width = 34, Height = 34 };
                foreach (var child in previews) mosaic.Children.Add(AppImage(child,15));
                var folder = new Border { Child=mosaic, Width=44, Height=39, CornerRadius=new CornerRadius(7), Background=new SolidColorBrush(Color.FromArgb(56,108,143,192)), BorderBrush=new SolidColorBrush(Color.FromArgb(85,108,143,192)), BorderThickness=new Thickness(0) };
                AddTile(name,folder,()=>OpenGroup(name));
            }
        }
    }
    private Style style;
    private Style TileStyle()
    {
        if (style != null) return style;
        style = new Style(typeof(Button));
        var template = new ControlTemplate(typeof(Button));
        var border = new FrameworkElementFactory(typeof(Border)); border.Name = "Tile";
        border.SetValue(Border.CornerRadiusProperty,new CornerRadius(8));
        border.SetValue(Border.BackgroundProperty,Brushes.Transparent);
        var content = new FrameworkElementFactory(typeof(ContentPresenter)); content.SetValue(ContentPresenter.HorizontalAlignmentProperty,HorizontalAlignment.Center); content.SetValue(ContentPresenter.VerticalAlignmentProperty,VerticalAlignment.Center);
        border.SetValue(Border.PaddingProperty, new TemplateBindingExtension(Control.PaddingProperty)); border.AppendChild(content); template.VisualTree=border;
        foreach (var prop in new[]{UIElement.IsMouseOverProperty,UIElement.IsKeyboardFocusedProperty}) {
            var trigger=new Trigger { Property=prop,Value=true };
            trigger.Setters.Add(new Setter(Border.BackgroundProperty,new SolidColorBrush(Color.FromArgb(25,138,153,179)),"Tile")); template.Triggers.Add(trigger);
        }
        style.Setters.Add(new Setter(Control.TemplateProperty,template));return style;
    }
    private FrameworkElement AppImage(Entry app,int size)
    {
        if (app.icon != null && File.Exists(app.icon)) {
            if (!images.TryGetValue(app.icon,out var bitmap)) {
                try { var b = new BitmapImage(); b.BeginInit(); b.CacheOption=BitmapCacheOption.OnLoad; b.DecodePixelWidth=64; b.UriSource=new Uri(app.icon); b.EndInit(); b.Freeze(); images[app.icon]=bitmap=b; } catch { bitmap=null; }
            }
            if (bitmap!=null) return new Image { Source=bitmap, Width=size, Height=size, Stretch=Stretch.Uniform };
        }
        return new TextBlock { Text=app.title.Substring(0,1), Foreground=query.Foreground, FontSize=size*0.65, Height=size, Width=size, TextAlignment=TextAlignment.Center };
    }
    private void AddTile(string name,FrameworkElement icon,Action action)
    {
        var body=new StackPanel { Width=94 };
        var top=new Grid { Height=45 }; top.Children.Add(icon); body.Children.Add(top);
        body.Children.Add(new TextBlock { Text=name, Foreground=query.Foreground, FontSize=12, TextAlignment=TextAlignment.Center, TextWrapping=TextWrapping.Wrap, TextTrimming=TextTrimming.CharacterEllipsis, Height=33, Margin=new Thickness(2,3,2,0) });
        var button=new Button { Content=body, Width=96, Height=86, Padding=new Thickness(0), Margin=new Thickness(2,2,2,2), ToolTip=name, Style=TileStyle(), Cursor=Cursors.Hand, Focusable=false };
        AutomationProperties.SetName(button,name); button.Click+=(_,_)=>action();tiles.Children.Add(button);
    }
    private void Launch(Entry app)
    {
        try {
            ProcessStartInfo start;
            const string prefix=@"explorer.exe shell:AppsFolder\";
            if (app.path.StartsWith(prefix,StringComparison.OrdinalIgnoreCase)) {
                start=new ProcessStartInfo(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows),"explorer.exe"));
                start.ArgumentList.Add(app.path.Substring("explorer.exe ".Length));
            } else if (Path.IsPathFullyQualified(app.path) || Regex.IsMatch(app.path,@"^steam://(?:run|rungameid)/\d+$",RegexOptions.IgnoreCase))
                start=new ProcessStartInfo(app.path);
            else throw new InvalidOperationException("Неизвестный тип ярлыка.");
            start.UseShellExecute=true;Process.Start(start);api.HideMainWindow();
        } catch(Exception ex) { MessageBox.Show(window,"Не удалось открыть «"+app.title+"».\n"+ex.Message,"Библиотека приложений",MessageBoxButton.OK,MessageBoxImage.Information); }
    }
    public void Dispose()
    {
        disposed=true;
        if (window == null || !window.Dispatcher.CheckAccess() || panel == null) return;
        query.TextChanged-=QueryChanged;window.IsVisibleChanged-=WindowChanged;window.Activated-=Activated;window.PreviewKeyDown-=OnKey;
        if(history!=null)history.IsVisibleChanged-=SecondaryChanged;if(contextMenu!=null)contextMenu.IsVisibleChanged-=SecondaryChanged;
        host.Children.Remove(panel);
    }
}
