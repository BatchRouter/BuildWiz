# Checks the Windows files. It installs and removes the app, so run it only on a computer for tests.
# An app with more to check has a packaging/check-install.ps1, which runs before the install, after it
# and after the removal, and gets that moment: before, installed or removed.
param(
    [Parameter(Mandatory)] [ValidateSet('x64', 'arm64')] [string] $Architecture,
    [Parameter(Mandatory)] [string] $Files
)
$ErrorActionPreference = 'Stop'
$files = (Resolve-Path -LiteralPath $Files).Path
$root = $env:APP_ROOT
$name = $env:APP_SLUG
$version = $env:APP_VERSION
$place = Join-Path $env:LOCALAPPDATA "Programs\$env:APP_NAME"
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) "$env:APP_NAME.lnk"
$registration = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{$env:APP_GUID}_is1"
$setup = "$name-windows-$Architecture-setup.exe"
$quiet = '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'

function Test-App([string] $Moment) {
    $more = Join-Path $root 'packaging/check-install.ps1'
    if (Test-Path -LiteralPath $more) { & $more $Moment }
}

function Assert-Program([string] $Program) {
    # The pipeline makes PowerShell wait for a program that has a window.
    $says = (& $Program --version | Out-String).Trim()
    if ($says -ne "$name $version") { throw "$Program says '$says'." }
}

foreach ($left in $place, $shortcut, $registration) {
    if (Test-Path -LiteralPath $left) { throw "$left is here already." }
}
Test-App before
$stage = [IO.Directory]::CreateTempSubdirectory("$name-test-")
try {
    Expand-Archive -LiteralPath (Join-Path $files "$name-windows-$Architecture.zip") -DestinationPath $stage
    Assert-Program (Join-Path $stage "$name.exe")

    # Gives install.ps1 this build's setup program. The function runs inside install.ps1 and sees
    # that script's variables first, so it reads only names that install.ps1 does not use.
    $testProgram = Join-Path $files $setup
    $testWeb = "$env:APP_REPOSITORY/releases/download/v$version"
    $sum = (Get-FileHash -LiteralPath $testProgram -Algorithm SHA256).Hash.ToLowerInvariant()
    $testSums = "$sum  $setup"
    function Invoke-WebRequest {
        param([switch] $UseBasicParsing, [string] $Uri, [string] $OutFile)
        switch ($Uri) {
            "$testWeb/SHA256SUMS" { Set-Content -LiteralPath $OutFile -Value $testSums }
            "$testWeb/$(Split-Path $testProgram -Leaf)" { Copy-Item -LiteralPath $testProgram -Destination $OutFile }
            default { throw "install.ps1 asked for $Uri." }
        }
    }
    Set-Item "Env:$($name.ToUpperInvariant())_VERSION" "v$version"
    # The second time replaces the first copy.
    foreach ($time in 1, 2) {
        & (Join-Path $root 'install.ps1')
        foreach ($document in Get-ChildItem -LiteralPath $stage -File) {
            $copy = Join-Path $place $document.Name
            if ((Get-FileHash -LiteralPath $copy).Hash -ne (Get-FileHash -LiteralPath $document.FullName).Hash) {
                throw "$copy is not the file in the ZIP."
            }
        }
        Assert-Program (Join-Path $place "$name.exe")
        $target = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut).TargetPath
        if ($target -ne (Join-Path $place "$name.exe")) { throw "The Start menu opens '$target'." }
        if ((Get-ItemProperty -LiteralPath $registration).DisplayVersion -ne $version) { throw 'Windows lists another version.' }
        Test-App installed
    }
    $testSums = ('0' * 64) + "  $setup"
    $refused = $false
    try { & (Join-Path $root 'install.ps1') } catch { $refused = $_.Exception.Message -like '*damaged*' }
    if (-not $refused) { throw 'install.ps1 accepted a damaged download.' }

    $app = Start-Process -FilePath (Join-Path $place "$name.exe") -PassThru
    $window = 0
    for ($try = 0; $try -lt 60 -and $window -eq 0 -and -not $app.HasExited; $try++) {
        Start-Sleep -Milliseconds 500
        $app.Refresh()
        $window = $app.MainWindowHandle
    }
    if ($window -eq 0) { Write-Warning 'No window. A test computer without a graphics driver cannot show one.' }
    if (-not $app.HasExited) { $app.Kill(); $app.WaitForExit() }

    $removed = Start-Process -FilePath (Join-Path $place 'unins000.exe') -ArgumentList $quiet -Wait -PassThru
    if ($removed.ExitCode -ne 0) { throw "The uninstaller ended with status $($removed.ExitCode)." }
    foreach ($left in (Join-Path $place "$name.exe"), $shortcut, $registration) {
        if (Test-Path -LiteralPath $left) { throw "The uninstaller left $left." }
    }
    Test-App removed
    Write-Output 'The ZIP, the setup, install.ps1 and the uninstaller passed.'
} finally {
    $stage.Delete($true)
}
