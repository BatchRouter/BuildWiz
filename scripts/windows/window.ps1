# Checks that a program opens its window, and closes it again.
#   pwsh window.ps1 <program>
# GitHub's Windows computers have no graphics driver and so no OpenGL that programs can use. A program
# that needs it shows a message box there or ends, which does not count as a window.
param([Parameter(Mandatory)] [string] $Program)
$ErrorActionPreference = 'Stop'

Add-Type -Namespace BuildWiz -Name Window -MemberDefinition @'
[DllImport("user32.dll", CharSet = CharSet.Unicode)]
public static extern int GetClassName(IntPtr window, System.Text.StringBuilder name, int size);
'@

$app = Start-Process -FilePath $Program -PassThru
try {
    for ($try = 0; $try -lt 60 -and -not $app.HasExited -and $app.MainWindowHandle -eq 0; $try++) {
        Start-Sleep -Milliseconds 500
        $app.Refresh()
    }
    if ($app.HasExited) { throw "$Program ended with status $($app.ExitCode) and showed no window." }
    $class = [Text.StringBuilder]::new(256)
    [void][BuildWiz.Window]::GetClassName($app.MainWindowHandle, $class, $class.Capacity)
    if ("$class" -eq '#32770') { throw "$Program showed a message box and no window." }
    if ("$class" -eq '') { throw "$Program showed no window." }
    Write-Output "$Program opened its window."
} finally {
    if (-not $app.HasExited) { $app.Kill(); $app.WaitForExit() }
}
