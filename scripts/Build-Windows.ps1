[CmdletBinding()]
param(
    [string]$PackageSource,
    [string]$OutputDirectory,
    [switch]$SkipRestore
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).ProviderPath
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root 'artifacts\public-win-x64' }
$OutputDirectory = [IO.Path]::GetFullPath($OutputDirectory)
if (Test-Path -LiteralPath $OutputDirectory) { throw 'Choose a new output folder. Existing artifacts are never replaced.' }
if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) { throw 'The WinUI client must be built on Windows.' }
function Invoke-FufuChecked([string]$Program, [string[]]$CommandArguments) {
    & $Program @CommandArguments
    if ($LASTEXITCODE -ne 0) { throw "$Program exited with $LASTEXITCODE" }
}
$client = 'client/FufuLauncher/FufuLauncher.csproj'
$tests = 'client/FufuLauncher.Tests/FufuLauncher.Tests.csproj'
Push-Location -LiteralPath $root
try {
    if (!$SkipRestore) {
        $more = @()
        if ($PackageSource) { $more = @('--source', $PackageSource) }
        foreach ($csproj in @($client,$tests)) {
            Invoke-FufuChecked 'dotnet' (@('restore', $csproj, '-p:Platform=x64') + $more)
        }
    }
    Invoke-FufuChecked 'dotnet' @('test',$tests,'--no-restore','-c','Release','-p:Platform=x64')
    Invoke-FufuChecked 'python' @('-B','-m','unittest','discover','-s','server/tests','-t','server')
    Invoke-FufuChecked 'dotnet' @('build',$client,'--no-restore','-c','Release','-p:Platform=x64','-m:3',
        '-r','win-x64','--self-contained','true','-p:PublishSingleFile=false','-t:Rebuild','-p:FufuUiSmoke=false',
        '-p:DebugType=none','-p:DebugSymbols=false',"-p:PathMap=$root=/_/src",'-o',($OutputDirectory + [IO.Path]::DirectorySeparatorChar))
    & (Join-Path $PSScriptRoot 'Copy-CompiledViews.ps1') -OutputDirectory $OutputDirectory
    foreach ($file in @('FufuLauncher.exe','FufuLauncher.dll','FufuLauncher.pri','standalone.json')) {
        if (!(Test-Path -LiteralPath (Join-Path $OutputDirectory $file) -PathType Leaf)) {
            throw "Expected output is missing: $file"
        }
    }
    $cfg = Get-Content -LiteralPath (Join-Path $OutputDirectory 'standalone.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($cfg.UpdateFeed -or $cfg.PluginStore -or $cfg.Telemetry -or $cfg.CloudSync) { throw 'Unexpected service enabled in public defaults.' }
    Invoke-FufuChecked 'python' @('-B','scripts/tests/collect_licenses.py',(Join-Path $OutputDirectory 'ThirdParty'))
    Copy-Item -LiteralPath 'LICENSE' -Destination $OutputDirectory
    Write-Output "Public desktop build and notices: $OutputDirectory"
}
finally {
    Pop-Location
}
