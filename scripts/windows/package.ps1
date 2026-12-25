# Makes the Windows files: a portable ZIP and a setup program for one account. app.py runs it.
param(
    [Parameter(Mandatory)] [ValidateSet('x64', 'arm64')] [string] $Architecture,
    [Parameter(Mandatory)] [string] $Program,
    [Parameter(Mandatory)] [string] $Documents,
    [Parameter(Mandatory)] [string] $Output
)
$ErrorActionPreference = 'Stop'
$name = $env:APP_SLUG
$compiler = & (Join-Path $PSScriptRoot 'install-compiler.ps1') -Destination (Join-Path ($env:RUNNER_TEMP ?? [IO.Path]::GetTempPath()) 'buildwiz-inno')
$folder = (New-Item -ItemType Directory -Force -Path $Output).FullName
$stage = [IO.Directory]::CreateTempSubdirectory("$name-package-")
try {
    Copy-Item -LiteralPath $Program -Destination (Join-Path $stage "$name.exe")
    Copy-Item -Path (Join-Path $Documents '*') -Destination $stage
    Compress-Archive -Path (Join-Path $stage '*') -DestinationPath (Join-Path $folder "$name-windows-$Architecture.zip") -Force
    $settings = @(
        "/DName=$env:APP_NAME", "/DSlug=$name", "/DGuid=$env:APP_GUID", "/DVersion=$env:APP_VERSION"
        "/DPublisher=$env:APP_PUBLISHER", "/DPublisherUrl=$env:APP_PUBLISHER_URL", "/DRepository=$env:APP_REPOSITORY"
        "/DArchitecture=$Architecture", "/DAppRoot=$env:APP_ROOT", "/DPackageDir=$stage", "/DOutputDir=$folder"
    )
    if ($env:APP_AFTER_INSTALL) {
        $settings += "/DAfterInstall=$env:APP_AFTER_INSTALL", "/DAfterInstallText=$env:APP_AFTER_INSTALL_TEXT"
    }
    & $compiler @settings (Join-Path $PSScriptRoot 'setup.iss')
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup ended with status $LASTEXITCODE." }
} finally {
    $stage.Delete($true)
}
