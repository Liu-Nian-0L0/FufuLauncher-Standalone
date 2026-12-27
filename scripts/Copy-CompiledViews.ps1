[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
$app = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\client\FufuLauncher')).ProviderPath
$intermediate = Join-Path $app 'obj\x64\Release\net8.0-windows10.0.26100.0\win-x64'
$destination = (Resolve-Path -LiteralPath $OutputDirectory).ProviderPath
if (!(Test-Path -LiteralPath (Join-Path $destination 'FufuLauncher.pri') -PathType Leaf)) {
    throw 'Expected an isolated WinUI build with a resource index.'
}
# Passing an absolute output path to the WinUI targets can leave compiled views in obj.
# Derive the allowlist from the live XAML sources. Never copy stale views or embed duplicates.
$views = @('Shared\PlayTimeCard.xbf')
foreach ($file in Get-ChildItem -LiteralPath $app -Recurse -Filter '*.xaml' -File) {
    $path = $file.FullName.Substring($app.Length + 1)
    if ($path -notmatch '^(?i:obj|bin)\\') {
        $views += [IO.Path]::ChangeExtension($path, '.xbf')
    }
}
foreach ($name in $views) {
    $source = Join-Path $intermediate $name
    $target = Join-Path $destination $name
    if (!(Test-Path -LiteralPath $source -PathType Leaf) -or (Get-Item -LiteralPath $source).Length -eq 0) {
        throw "Missing compiled XAML: $name"
    }
    if (!(Test-Path -LiteralPath $target)) {
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target)) | Out-Null
        [IO.File]::Copy($source, $target, $false)
    }
    if ((Get-FileHash -LiteralPath $source).Hash -ne (Get-FileHash -LiteralPath $target).Hash) {
        throw "Mismatched compiled XAML: $name"
    }
}
$actual = @(Get-ChildItem -LiteralPath $destination -File -Recurse -Filter '*.xbf')
if ($views.Count -ne $actual.Count) { throw 'Unexpected compiled views. Use a new build directory.' }
Write-Output "Compiled WinUI views checked: $($views.Count)"
