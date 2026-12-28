# Checks that a program opens its window, and closes it again.
#   pwsh window.ps1 <program>
# GitHub's Windows computers have no graphics driver and so no OpenGL that programs can use. A program
# that needs it shows a message box there or ends, which does not count as a window.
param([Parameter(Mandatory)] [string] $Program)
$ErrorActionPreference = 'Stop'

# Process.MainWindowHandle can be a helper window without a title, which winit opens before the real one.
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

public static class TitledWindows {
    delegate bool Visit(IntPtr window, IntPtr data);
    [DllImport("user32.dll")] static extern bool EnumWindows(Visit visit, IntPtr data);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out int process);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr window, StringBuilder text, int size);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr window, StringBuilder text, int size);

    // The class of every visible window with a title that the process has.
    public static string[] Classes(int process) {
        var found = new List<string>();
        EnumWindows((window, data) => {
            int owner;
            var text = new StringBuilder(256);
            GetWindowThreadProcessId(window, out owner);
            if (owner == process && IsWindowVisible(window) && GetWindowText(window, text, text.Capacity) > 0) {
                GetClassName(window, text, text.Capacity);
                found.Add(text.ToString());
            }
            return true;
        }, IntPtr.Zero);
        return found.ToArray();
    }
}
'@

$app = Start-Process -FilePath $Program -PassThru
try {
    $classes = @()
    for ($try = 0; $try -lt 60 -and -not $app.HasExited -and -not $classes; $try++) {
        Start-Sleep -Milliseconds 500
        $classes = [TitledWindows]::Classes($app.Id)
    }
    # The first pictures can still fail. The window is then gone, and a message box can be in its place.
    if ($classes) { Start-Sleep -Seconds 2; $classes = [TitledWindows]::Classes($app.Id) }
    if ($app.HasExited) { throw "$Program ended with status $($app.ExitCode) and shows no window." }
    if (-not $classes) { throw "$Program showed no window." }
    if ('#32770' -in $classes) { throw "$Program showed a message box and no window." }
    Write-Output "$Program opened its window."
} finally {
    if (-not $app.HasExited) { $app.Kill(); $app.WaitForExit() }
}
