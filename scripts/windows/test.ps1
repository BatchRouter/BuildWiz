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
$programs = -split $env:APP_PROGRAMS
$window = "$env:APP_WINDOW.exe"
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

function Assert-Programs([string] $Folder) {
    foreach ($program in $programs) {
        # The pipeline makes PowerShell wait for a program that has a window.
        $says = (& (Join-Path $Folder "$program.exe") --version | Out-String).Trim()
        if ($says -notin ($programs | ForEach-Object { "$_ $version" })) { throw "$program in $Folder says '$says'." }
    }
    foreach ($pair in (-split $env:APP_ALIASES).Where({ $_ })) {
        $old, $program = $pair -split '=' | ForEach-Object { Get-FileHash -LiteralPath (Join-Path $Folder "$_.exe") }
        if ($old.Hash -ne $program.Hash) { throw "$pair in ${Folder}: these are different programs." }
    }
}

# The user's PATH as Windows keeps it, with its kind, because an install must not change that.
function Get-UserPath {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment')
    try {
        $value = $key.GetValue('Path', $null, 'DoNotExpandEnvironmentNames')
        if ($null -ne $value) { "$($key.GetValueKind('Path')) $value" }
    } finally {
        $key.Dispose()
    }
}

foreach ($left in $place, $shortcut, $registration) {
    if (Test-Path -LiteralPath $left) { throw "$left is here already." }
}
Test-App before
$pathBefore = Get-UserPath
$stage = [IO.Directory]::CreateTempSubdirectory("$name-test-")
try {
    Expand-Archive -LiteralPath (Join-Path $files (Get-Item "Env:APP_ARCHIVE_windows_$Architecture").Value) -DestinationPath $stage
    Assert-Programs $stage

    # Gives install.ps1 this build's setup program. The function runs inside install.ps1 and sees
    # that script's variables first, so it reads only names that install.ps1 does not use.
    $testProgram = Join-Path $files $setup
    $testWeb = "$env:APP_REPOSITORY/releases/download/v$version"
    $sum = (Get-FileHash -LiteralPath $testProgram -Algorithm SHA256).Hash.ToLowerInvariant()
    $testSums = "$sum  $setup"
    function Invoke-WebRequest {
        param([switch] $UseBasicParsing, [string] $Uri, [string] $OutFile)
        switch ($Uri) {
            "$testWeb/$env:APP_CHECKSUMS" { Set-Content -LiteralPath $OutFile -Value $testSums }
            "$testWeb/$(Split-Path $testProgram -Leaf)" { Copy-Item -LiteralPath $testProgram -Destination $OutFile }
            default { throw "install.ps1 asked for $Uri." }
        }
    }
    Set-Item "Env:$($name.ToUpperInvariant())_VERSION" "v$version"
    # The second time replaces the first copy.
    foreach ($time in 1, 2) {
        if ($env:APP_HAS_INSTALL_TEST) {
            $installed = Start-Process -FilePath $testProgram -ArgumentList $quiet -Wait -PassThru
            if ($installed.ExitCode -ne 0) { throw "The setup ended with status $($installed.ExitCode)." }
        } else {
            & (Join-Path $root 'install.ps1')
        }
        foreach ($document in Get-ChildItem -LiteralPath $stage -File) {
            $copy = Join-Path $place $document.Name
            if ((Get-FileHash -LiteralPath $copy).Hash -ne (Get-FileHash -LiteralPath $document.FullName).Hash) {
                throw "$copy is not the file in the ZIP."
            }
        }
        Assert-Programs $place
        $target = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut).TargetPath
        if ($target -ne (Join-Path $place $window)) { throw "The Start menu opens '$target'." }
        if ((Get-ItemProperty -LiteralPath $registration).DisplayVersion -ne $version) { throw 'Windows lists another version.' }
        $times = @((Get-UserPath) -replace '^\w+ ' -split ';' -eq $place).Count
        if ($times -ne [int][bool] $env:APP_HAS_COMMANDS) { throw "The user's PATH has $place $times times." }
        Test-App installed
    }
    if (-not $env:APP_HAS_INSTALL_TEST) {
        $testSums = ('0' * 64) + "  $setup"
        $refused = $false
        try { & (Join-Path $root 'install.ps1') } catch { $refused = $_.Exception.Message -like '*damaged*' }
        if (-not $refused) { throw 'install.ps1 accepted a damaged download.' }
    }

    $app = Start-Process -FilePath (Join-Path $place $window) -PassThru
    $handle = 0
    for ($try = 0; $try -lt 60 -and $handle -eq 0 -and -not $app.HasExited; $try++) {
        Start-Sleep -Milliseconds 500
        $app.Refresh()
        $handle = $app.MainWindowHandle
    }
    if ($handle -eq 0) { Write-Warning 'No window. A test computer without a graphics driver cannot show one.' }
    if (-not $app.HasExited) { $app.Kill(); $app.WaitForExit() }

    $removed = Start-Process -FilePath (Join-Path $place 'unins000.exe') -ArgumentList $quiet -Wait -PassThru
    if ($removed.ExitCode -ne 0) { throw "The uninstaller ended with status $($removed.ExitCode)." }
    foreach ($left in (Join-Path $place $window), $shortcut, $registration) {
        if (Test-Path -LiteralPath $left) { throw "The uninstaller left $left." }
    }
    if ($env:APP_AFTER_INSTALL) {
        # What the setup started the app for can add a folder that stays, as when StoreWiz gets ExeWiz.
        $now = (Get-UserPath) -replace '^\w+ ' -split ';'
        $lost = $pathBefore -replace '^\w+ ' -split ';' | Where-Object { $_ -and $_ -notin $now }
        if ($lost) { throw "The user's PATH lost $lost." }
        if ($place -in $now) { throw "The uninstaller left $place in the user's PATH." }
    } elseif ((Get-UserPath) -cne $pathBefore) {
        throw "The uninstaller did not put the user's PATH back."
    }
    Test-App removed
    Write-Output 'The ZIP, the setup and the uninstaller passed.'
} finally {
    $stage.Delete($true)
}
