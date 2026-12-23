// SolidWorks Copilot TaskPane 加载项（C# 5 语法，兼容 .NET Framework 4.8 内置 csc.exe）
// 作用：在 SolidWorks 右侧任务窗格里嵌一个浏览器控件，指向本地服务 http://127.0.0.1:8765/ie
// 加载项本身不读写模型，只做界面宿主。

using System;
using System.Drawing;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Microsoft.Win32;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swpublished;

namespace SwCopilot
{
    [ComVisible(true)]
    [Guid("B6D3F1A2-7C4E-4F3B-9A51-2E8D6C0B7F45")]
    [ProgId("SwCopilot.Addin")]
    public class SwCopilotAddin : ISwAddin
    {
        private const string PanelUrl = "http://127.0.0.1:8765/ie";

        private ISldWorks _swApp;
        private int _cookie;
        private ITaskpaneView _taskPane;
        private PaneHost _host;

        // ---------- SolidWorks 入口 ----------
        public bool ConnectToSW(object ThisSW, int Cookie)
        {
            _swApp = (ISldWorks)ThisSW;
            _cookie = Cookie;

            try
            {
                string dllDir = System.IO.Path.GetDirectoryName(typeof(SwCopilotAddin).Assembly.Location);
                string icon = System.IO.Path.Combine(dllDir, "SwCopilotAddin.bmp");
                _taskPane = _swApp.CreateTaskpaneView2(icon, "Copilot 建议卡");

                if (_taskPane != null)
                {
                    _host = new PaneHost(PanelUrl);
                    IntPtr hwnd = _host.Handle;   // 取句柄（会强制创建）

                    bool shown = false;
                    try { shown = _taskPane.DisplayWindowFromHandlex64((long)hwnd.ToInt64()); }
                    catch { shown = false; }

                    if (!shown)
                    {
                        // 旧接口兜底（个别版本/32 位环境）
                        try { shown = _taskPane.DisplayWindowFromHandle(hwnd.ToInt32()); }
                        catch { shown = false; }
                    }

                    _host.Start();
                }
            }
            catch (Exception ex)
            {
                MessageBox.Show("Copilot 任务窗格创建失败：" + ex.Message);
            }
            return true;
        }

        public bool DisconnectFromSW()
        {
            try
            {
                if (_taskPane != null) { _taskPane.DeleteView(); _taskPane = null; }
                if (_host != null) { _host.Dispose(); _host = null; }
            }
            catch { }
            return true;
        }

        // ---------- COM 注册（RegAsm 时由 .NET 调用） ----------
        [ComRegisterFunction]
        public static void RegisterFunction(Type t)
        {
            try
            {
                string guid = "{" + t.GUID.ToString().ToUpper() + "}";

                // SolidWorks 插件列表条目
                using (RegistryKey k = Registry.LocalMachine.CreateSubKey(@"SOFTWARE\SolidWorks\AddIns\" + guid))
                {
                    k.SetValue(null, 0, RegistryValueKind.DWord);
                    k.SetValue("Title", "SolidWorks Copilot");
                    k.SetValue("Description", "只读状态面板 + 白名单采纳（老手建议卡）");
                }

                // 随 SolidWorks 启动自动加载
                using (RegistryKey k2 = Registry.CurrentUser.CreateSubKey(@"Software\SolidWorks\AddInsStartup\" + guid))
                {
                    k2.SetValue(null, 1, RegistryValueKind.DWord);
                }

                // 让任务窗格里的 WebBrowser 用 IE11 模式（否则是 IE7 怪异模式）
                using (RegistryKey em = Registry.CurrentUser.CreateSubKey(
                    @"Software\Microsoft\Internet Explorer\Main\FeatureControl\FEATURE_BROWSER_EMULATION"))
                {
                    em.SetValue("SLDWORKS.exe", 11001, RegistryValueKind.DWord);
                }
            }
            catch (Exception ex)
            {
                MessageBox.Show("写入注册表失败（请用管理员身份运行 RegAsm）：" + ex.Message);
            }
        }

        [ComUnregisterFunction]
        public static void UnregisterFunction(Type t)
        {
            try
            {
                string guid = "{" + t.GUID.ToString().ToUpper() + "}";
                Registry.LocalMachine.DeleteSubKeyTree(@"SOFTWARE\SolidWorks\AddIns\" + guid, false);
                Registry.CurrentUser.DeleteSubKeyTree(@"Software\SolidWorks\AddInsStartup\" + guid, false);
                using (RegistryKey em = Registry.CurrentUser.OpenSubKey(
                    @"Software\Microsoft\Internet Explorer\Main\FeatureControl\FEATURE_BROWSER_EMULATION", true))
                {
                    if (em != null) { em.DeleteValue("SLDWORKS.exe", false); }
                }
            }
            catch { }
        }
    }

    // ---------- 任务窗格里的宿主控件：顶部工具条 + WebBrowser ----------
    public class PaneHost : UserControl
    {
        private readonly string _url;
        private readonly WebBrowser _wb;

        public PaneHost(string url)
        {
            _url = url;
            Dock = DockStyle.Fill;
            BackColor = Color.White;
            Width = 360;
            Height = 800;

            FlowLayoutPanel bar = new FlowLayoutPanel();
            bar.Dock = DockStyle.Top;
            bar.FlowDirection = FlowDirection.LeftToRight;
            bar.WrapContents = false;
            bar.AutoSize = true;
            bar.BackColor = Color.FromArgb(243, 245, 248);

            Button btnReload = new Button();
            btnReload.Text = "刷新";
            btnReload.Width = 56;
            btnReload.Height = 24;
            btnReload.Click += delegate { Start(); };

            Button btnBrowser = new Button();
            btnBrowser.Text = "浏览器打开";
            btnBrowser.Width = 88;
            btnBrowser.Height = 24;
            btnBrowser.Click += delegate
            {
                try { System.Diagnostics.Process.Start("http://127.0.0.1:8765/"); }
                catch { }
            };

            bar.Controls.Add(btnReload);
            bar.Controls.Add(btnBrowser);

            _wb = new WebBrowser();
            _wb.Dock = DockStyle.Fill;
            _wb.ScriptErrorsSuppressed = true;
            _wb.AllowWebBrowserDrop = false;
            _wb.IsWebBrowserContextMenuEnabled = false;

            // 先加 Fill，后加 Top：WinForms 按 z-order 先布局 Top
            Controls.Add(_wb);
            Controls.Add(bar);
        }

        // 由 Addin 在挂到 TaskPane 之后调用
        public void Start()
        {
            if (!PortOpen("127.0.0.1", 8765))
            {
                _wb.DocumentText = BuildOfflineHtml();
                return;
            }
            try { _wb.Navigate(_url); }
            catch { }
        }

        private static bool PortOpen(string host, int port)
        {
            try
            {
                using (TcpClient c = new TcpClient())
                {
                    IAsyncResult ar = c.BeginConnect(host, port, null, null);
                    bool ok = ar.AsyncWaitHandle.WaitOne(300, false);
                    if (!ok) { return false; }
                    c.EndConnect(ar);
                    return true;
                }
            }
            catch { return false; }
        }

        private static string BuildOfflineHtml()
        {
            return "<html><head><meta charset='utf-8'></head>"
                 + "<body style='font:12px Microsoft YaHei,Arial;color:#1b2430;padding:14px;line-height:1.7'>"
                 + "<b>本地服务还没启动</b><br>"
                 + "在命令行进入 solidworks-copilot 目录，运行：<br>"
                 + "<code style='background:#eef2f8;padding:2px 5px'>python server.py</code><br><br>"
                 + "启动后点左上角「刷新」。<br>"
                 + "（面板只监听本机 127.0.0.1:8765）</body></html>";
        }
    }
}
