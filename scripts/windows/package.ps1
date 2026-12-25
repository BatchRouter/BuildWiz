# Makes the Windows files: a portable ZIP and a setup program for one account. app.py runs it.
param(
    [Parameter(Mandatory)] [ValidateSet('x64', 'arm64')] [string] $Architecture,
    [Parameter(Mandatory)] [string] $Programs,
    [Parameter(Mandatory)] [string] $Documents,
    [Parameter(Mandatory)] [string] $Output
)
$ErrorActionPreference = 'Stop'
$name = $env:APP_SLUG
$compiler = & (Join-Path $PSScriptRoot 'install-compiler.ps1') -Destination (Join-Path ($env:RUNNER_TEMP ?? [IO.Path]::GetTempPath()) 'buildwiz-inno')
$folder = (New-Item -ItemType Directory -Force -Path $Output).FullName
$stage = [IO.Directory]::CreateTempSubdirectory("$name-package-")
try {
    foreach ($program in -split $env:APP_PROGRAMS) { Copy-Item -LiteralPath (Join-Path $Programs "$program.exe") -Destination $stage }
    foreach ($pair in (-split $env:APP_ALIASES).Where({ $_ })) {
        $old, $program = $pair -split '='
        Copy-Item -LiteralPath (Join-Path $stage "$program.exe") -Destination (Join-Path $stage "$old.exe")
    }
    Copy-Item -Path (Join-Path $Documents '*') -Destination $stage
    Compress-Archive -Path (Join-Path $stage '*') -DestinationPath (Join-Path $folder (Get-Item "Env:APP_ARCHIVE_windows_$Architecture").Value) -Force
    $settings = @(
        "/DName=$env:APP_NAME", "/DSlug=$name", "/DWindow=$env:APP_WINDOW", "/DGuid=$env:APP_GUID", "/DVersion=$env:APP_VERSION"
        "/DPublisher=$env:APP_PUBLISHER", "/DPublisherUrl=$env:APP_PUBLISHER_URL", "/DRepository=$env:APP_REPOSITORY"
        "/DRegistryKey=$env:APP_REGISTRY_KEY"
        "/DArchitecture=$Architecture", "/DAppRoot=$env:APP_ROOT", "/DPackageDir=$stage", "/DOutputDir=$folder"
    )
    if ($env:APP_AFTER_INSTALL) {
        $settings += "/DAfterInstall=$env:APP_AFTER_INSTALL", "/DAfterInstallText=$env:APP_AFTER_INSTALL_TEXT"
    }
    if ($env:APP_HAS_COMMANDS) { $settings += '/DCommands' }
    if ($env:APP_SHORTCUT_ID) { $settings += "/DShortcutId=$env:APP_SHORTCUT_ID" }
    & $compiler @settings (Join-Path $PSScriptRoot 'setup.iss')
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup ended with status $LASTEXITCODE." }
} finally {
    $stage.Delete($true)
}
