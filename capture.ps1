# 截图工具
#   -Mode screen : 全屏截图
#   -Mode window : 指定进程的主窗口（PrintWindow，不受其他窗口遮挡影响）
param(
    [string]$Mode = "screen",
    [string]$Out = "D:\apps\GPUCaptions\shot.png",
    [int]$ProcId = 0
)

Add-Type -AssemblyName System.Drawing, System.Windows.Forms

# 让本进程按物理像素工作，否则高 DPI 下只能截到左上角一部分
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public class Dpi {
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern int GetSystemMetrics(int i);
}
"@
[Dpi]::SetProcessDPIAware() | Out-Null

if ($Mode -eq "screen") {
    $sw = [Dpi]::GetSystemMetrics(0)
    $sh = [Dpi]::GetSystemMetrics(1)
    $bmp = New-Object System.Drawing.Bitmap $sw, $sh
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen(0, 0, 0, 0, $bmp.Size)
    $g.Dispose()
    $bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
    Write-Output "screen saved: $Out (${sw}x${sh})"
    exit 0
}

$sig = @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class PW {
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc f, IntPtr l);
  public delegate bool EnumWindowsProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
  public struct RECT { public int L, T, R, B; }
  public static int LastW = 0;
  public static int LastH = 0;
  public static IntPtr FindByPid(uint pid) {
    IntPtr best = IntPtr.Zero; int bestArea = 0;
    EnumWindows((win, l) => {
      uint p; GetWindowThreadProcessId(win, out p);
      if (p != pid) return true;
      if (!IsWindowVisible(win)) return true;
      var sb = new StringBuilder(256); GetWindowText(win, sb, 256);
      if (sb.ToString() == "_q_titlebar" || sb.ToString().StartsWith("QTrayIcon")) return true;
      RECT r; GetWindowRect(win, out r);
      int ww = r.R - r.L, hh = r.B - r.T;
      if (ww > 100 && hh > 30 && ww * hh > bestArea) {
        bestArea = ww * hh; best = win;
      }
      return true;
    }, IntPtr.Zero);
    if (best != IntPtr.Zero) {
      RECT r2; GetWindowRect(best, out r2);
      LastW = r2.R - r2.L; LastH = r2.B - r2.T;
    }
    return best;
  }
}
"@
Add-Type -TypeDefinition $sig

$h = [IntPtr]::Zero
if ($ProcId -gt 0) { $h = [PW]::FindByPid([uint32]$ProcId) }
if ($h -eq [IntPtr]::Zero) { Write-Output "window not found"; exit 1 }
$w = [PW]::LastW
$hgt = [PW]::LastH

$bmp = New-Object System.Drawing.Bitmap $w, $hgt
$g = [System.Drawing.Graphics]::FromImage($bmp)
$dc = $g.GetHdc()
$ok = [PW]::PrintWindow($h, $dc, 2)
$g.ReleaseHdc($dc)
$g.Dispose()
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Write-Output "window saved: $Out (${w}x${hgt}) printwindow=$ok"
