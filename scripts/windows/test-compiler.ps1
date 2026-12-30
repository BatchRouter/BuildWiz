# Exercise the packaging helper without downloading or installing software.
$ErrorActionPreference = 'Stop'
# Load the HTTP exception type before shadowing the web cmdlet on a clean runner.
Import-Module Microsoft.PowerShell.Utility
$helper = Join-Path $PSScriptRoot 'install-compiler.ps1'
$pinned = 'a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c'

function Invoke-WebRequest {
    param([switch] $UseBasicParsing, [string] $Uri, [string] $OutFile, [int] $TimeoutSec)
    if ($Uri -ne 'https://github.com/jrsoftware/issrc/releases/download/is-6_7_4/innosetup-6.7.4.exe') { throw "Unexpected source: $Uri" }
    if ($TimeoutSec -ne 120 -or (Test-Path -LiteralPath $OutFile)) { throw 'Expected a fresh, time-limited download.' }
    $trial.paths += $OutFile
    $reply = $Replies[$trial.paths.Count - 1]
    if ($reply -eq 200) {
        Set-Content -LiteralPath $OutFile -Value 'complete'
        return
    }
    Set-Content -LiteralPath $OutFile -Value 'partial'
    if ($reply -eq 0) { throw [Threading.Tasks.TaskCanceledException]::new('timeout') }
    if ($reply -eq -1) { throw [Net.Http.HttpRequestException]::new('connection lost') }
    throw [Microsoft.PowerShell.Commands.HttpResponseException]::new("HTTP $reply", [Net.Http.HttpResponseMessage]::new($reply))
}

function Start-Sleep([int] $Seconds) { $trial.waits += $Seconds }

function Get-FileHash([string] $LiteralPath, [string] $Algorithm) {
    $trial.checks++
    if ($Algorithm -ne 'SHA256' -or (Get-Content -LiteralPath $LiteralPath) -ne 'complete') { throw 'Checked the wrong file.' }
    @{ Hash = if ($Corrupt) { '0' * 64 } else { $pinned } }
}

function Start-Process {
    param($FilePath, $ArgumentList, $WindowStyle, [switch] $Wait, [switch] $PassThru)
    if ($trial.checks -ne 1 -or $Corrupt -or (Get-Content -LiteralPath $FilePath) -ne 'complete') {
        throw 'Attempted to launch an unverified installer.'
    }
    $trial.starts++
    Set-Content -LiteralPath (Join-Path $place.FullName 'ISCC.exe') -Value 'compiler'
    @{ ExitCode = 0 }
}

function Test-Download([int[]] $Replies, [string] $Failure, [switch] $Corrupt) {
    $place = [IO.Directory]::CreateTempSubdirectory('compiler-test-')
    $trial = @{ paths = @(); waits = @(); checks = 0; starts = 0 }
    try {
        $errorText = ''
        try { $result = & $helper -Destination $place.FullName -WarningAction SilentlyContinue }
        catch { $errorText = $_.Exception.Message }
        if ($errorText -notlike $Failure) { throw "Responses $Replies returned '$errorText', expected '$Failure'." }
        $waits = @('', '2', '2,4')[$Replies.Count - 1]
        if ($trial.paths.Count -ne $Replies.Count -or ($trial.waits -join ',') -ne $waits) {
            throw "Unexpected requests or delays for $Replies."
        }
        if ($trial.checks -ne [int]($Replies[-1] -eq 200) -or $trial.starts -ne [int](!$Failure)) {
            throw "Wrong number of verifications or launches for $Replies."
        }
        foreach ($path in $trial.paths) {
            if (Test-Path -LiteralPath (Split-Path $path)) { throw 'Download folder left behind.' }
        }
        if (!$Failure) {
            $compiler = Join-Path $place.FullName 'ISCC.exe'
            if ($result -ne $compiler -or (& $helper -Destination $place.FullName) -ne $compiler -or $trial.starts -ne 1) {
                throw 'Expected a single compiler path and reuse on the next call.'
            }
        }
    } finally {
        Remove-Item -LiteralPath $place.FullName -Recurse -Force
    }
}

Test-Download @(200)
Test-Download @(503, 200)
Test-Download @(0, 429, 200)
Test-Download @(-1, 200)
Test-Download @(503, 503, 503) 'HTTP 503'
Test-Download @(404) 'HTTP 404'
Test-Download @(200) '*SHA-256 verification*' -Corrupt
Test-Download @(503, 200) '*SHA-256 verification*' -Corrupt
