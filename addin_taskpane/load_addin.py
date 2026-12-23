# -*- coding: utf-8 -*-
r"""把已编译的 SwCopilotAddin.dll 挂载到正在运行的 SolidWorks（无需管理员）。

用法：python load_addin.py
前提：已运行 build.ps1 产出 bin\SwCopilotAddin.dll，且已写入 HKCU 用户级 COM 注册
      （本脚本会自动补齐注册，若缺失）。
开机自启：无需管理员。用户级方案见 ../autostart.py --install（写 HKCU Run 并拉起守护，
      登录后自动拉起服务并挂载插件）；register.ps1 写 HKLM 仅作可选的系统级补充。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DLL = os.path.join(HERE, "bin", "SwCopilotAddin.dll")
GUID = "{B6D3F1A2-7C4E-4F3B-9A51-2E8D6C0B7F45}"


def ensure_user_reg():
    r"""补齐 HKCU\Software\Classes\CLSID 用户级 COM 注册（无需管理员）。"""
    import winreg
    asm = "SwCopilotAddin, Version=0.0.0.0, Culture=neutral, PublicKeyToken=null"
    cb = "file:///" + DLL.replace("\\", "/")
    base = "Software\\Classes\\CLSID\\" + GUID
    k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, base)
    winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "SwCopilot.SwCopilotAddin")
    inproc = winreg.CreateKey(k, "InprocServer32")
    for name, val in [("", "mscoree.dll"), ("ThreadingModel", "Both"),
                      ("Class", "SwCopilot.SwCopilotAddin"), ("Assembly", asm),
                      ("RuntimeVersion", "v4.0.30319"), ("CodeBase", cb)]:
        winreg.SetValueEx(inproc, name, 0, winreg.REG_SZ, val)
    ver = winreg.CreateKey(inproc, "0.0.0.0")
    for name, val in [("Class", "SwCopilot.SwCopilotAddin"), ("Assembly", asm),
                      ("RuntimeVersion", "v4.0.30319"), ("CodeBase", cb)]:
        winreg.SetValueEx(ver, name, 0, winreg.REG_SZ, val)
    winreg.SetValueEx(winreg.CreateKey(k, "ProgId"), "", 0, winreg.REG_SZ, "SwCopilot.Addin")
    for sub, val in [("Software\\Classes\\SwCopilot.Addin", "SwCopilot.SwCopilotAddin"),
                     ("Software\\Classes\\SwCopilot.Addin\\CLSID", GUID)]:
        winreg.SetValueEx(winreg.CreateKey(winreg.HKEY_CURRENT_USER, sub), "", 0, winreg.REG_SZ, val)
    winreg.SetValueEx(winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                      "Software\\SolidWorks\\AddInsStartup\\" + GUID), "", 0, winreg.REG_DWORD, 1)
    for h in (ver, inproc, k):
        h.Close()


def main():
    if not os.path.isfile(DLL):
        print("[x] 缺少 DLL：先运行 build.ps1")
        return 1
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        win32com.client.GetActiveObject("SldWorks.Application")
    except Exception:
        print("[x] 没有正在运行的 SolidWorks，请先启动 SW 2023")
        return 1
    ensure_user_reg()
    mod = win32com.client.gencache.EnsureModule("{83A33D31-27C5-11CE-BFD4-00400513BB57}", 0, 31, 0)
    sw = mod.SldWorks()
    sw.LoadAddIn(DLL)
    print("[OK] 已挂载：%s" % DLL)
    print("     查看右侧任务窗格「Copilot 建议卡」标签；确保 python server.py 在跑。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
