[CmdletBinding()]
param([Parameter(Mandatory)] [string] $Destination)

$ErrorActionPreference = 'Stop'
$directory = New-Item -ItemType Directory -Force -Path $Destination
$compiler = Join-Path $directory.FullName 'ISCC.exe'
if (Test-Path -LiteralPath $compiler -PathType Leaf) { return $compiler }

$source = 'https://github.com/jrsoftware/issrc/releases/download/is-6_7_4/innosetup-6.7.4.exe'
$digest = 'a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c'
$ProgressPreference = 'SilentlyContinue'
$stage = [IO.Directory]::CreateTempSubdirectory('buildwiz-inno-')
try {
    # A failed request can leave bytes on disk. Only the verified file gets an .exe name.
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        $part = Join-Path $stage.FullName "$attempt.part"
        try {
            Invoke-WebRequest -UseBasicParsing -Uri $source -OutFile $part -TimeoutSec 120
            break
        } catch [Net.Http.HttpRequestException], [Threading.Tasks.TaskCanceledException] {
            $status = if ($_.Exception -is [Net.Http.HttpRequestException]) { $_.Exception.StatusCode }
            if ($attempt -eq 3 -or ($status -and [int]$status -notin 408, 429, 500, 502, 503, 504)) { throw }
            $delay = 2 * $attempt
            Write-Warning "Inno Setup download attempt $attempt failed. Retrying in $delay seconds."
            Start-Sleep -Seconds $delay
        }
    }
    if ((Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash -ne $digest) {
        throw 'The downloaded Inno Setup compiler failed SHA-256 verification.'
    }

    $installer = Join-Path $stage.FullName 'innosetup-6.7.4.exe'
    [IO.File]::Move($part, $installer)
    $process = Start-Process -FilePath $installer -ArgumentList @(
        '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER', "/DIR=`"$($directory.FullName)`""
    ) -WindowStyle Hidden -Wait -PassThru
} finally {
    Remove-Item -LiteralPath $stage.FullName -Recurse -Force
}
if ($process.ExitCode -ne 0 -or !(Test-Path -LiteralPath $compiler -PathType Leaf)) {
    throw "Inno Setup compiler installation failed with status $($process.ExitCode)."
}
return $compiler
