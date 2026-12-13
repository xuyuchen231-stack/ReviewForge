param(
    [string]$InnoCompiler,
    [ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version = '0.2.0',
    [string]$OutputDirectory = '',
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $repo 'desktop-dist' }
$out = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Path $out -Force | Out-Null
if (-not $CheckOnly) {
    if (-not $InnoCompiler) { $InnoCompiler = Join-Path ([Environment]::GetEnvironmentVariable('ProgramFiles(x86)')) 'Inno Setup 6\ISCC.exe' }
    if (-not (Test-Path -LiteralPath $InnoCompiler -PathType Leaf)) { throw 'Set -InnoCompiler to the installed ISCC.exe.' }
}
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc -PathType Leaf)) { throw 'The Windows .NET Framework C# compiler is required.' }

$stage = Join-Path $out ('stage-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $stage | Out-Null
$app = Join-Path $stage 'ReviewForge.exe'
$source = Join-Path $PSScriptRoot 'ReviewForge.cs'
$compilerArgs = @('/nologo','/target:winexe','/platform:x64','/optimize+','/codepage:65001',"/out:$app",
    '/reference:System.Windows.Forms.dll','/reference:System.Drawing.dll','/reference:System.Web.Extensions.dll',$source)
& $csc @compilerArgs
if ($LASTEXITCODE -ne 0) { throw 'Desktop compilation failed.' }
$smoke = Start-Process -FilePath $app -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru
if ($smoke.ExitCode -ne 0) { throw 'Desktop construction and argument handling check failed.' }
if ($CheckOnly) {
    [pscustomobject]@{ DesktopExe=$app; Check='COMPILE_AND_SELF_TEST_PASSED' }
    return
}

# Copy only public tracked runtime files. Private workspaces are never eligible.
$gitPath = $repo.Replace('\','/')
$paths = @(git -c "safe.directory=$gitPath" -c core.quotepath=false -C $repo ls-files -- reviewforge-runtime reviewforge)
if ($LASTEXITCODE -ne 0) { throw 'Unable to enumerate tracked runtime files.' }
$paths += 'reviewforge-runtime/desktop_bridge.py'
foreach ($path in ($paths | Sort-Object -Unique)) {
    if ($path -match '(^|/)(tests|examples|workspace|outputs?|__pycache__)(/|$)' -or
        $path -match '(^|/)\.env($|\.(?!example$))') { continue }
    if ($path -notmatch '^[A-Za-z0-9_./ -]+$' -or $path -match '(^|/)\.\.(/|$)') { throw "Unexpected runtime path: $path" }
    $file = Join-Path $repo $path
    $destination = Join-Path $stage $path
    New-Item -ItemType Directory -Path (Split-Path -Parent $destination) -Force | Out-Null
    Copy-Item -LiteralPath $file -Destination $destination
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'README.md') -Destination (Join-Path $stage 'Getting-Started.md')

& $InnoCompiler "/DStageDir=$stage" "/DReleaseDir=$out" "/DProductVersion=$Version" (Join-Path $PSScriptRoot 'ReviewForge.iss')
if ($LASTEXITCODE -ne 0) { throw 'Installer build failed.' }
$setup = Join-Path $out 'ReviewForge-Setup-x64.exe'
$sha = (Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -LiteralPath (Join-Path $out 'ReviewForge-Setup-x64.exe.sha256') -Encoding ascii -Value "$sha  ReviewForge-Setup-x64.exe"
[pscustomobject]@{ Installer=$setup; SHA256=$sha; BuildStage=$stage }
