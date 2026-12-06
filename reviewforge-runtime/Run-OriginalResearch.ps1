[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $StudyPath,
    [Parameter(Mandatory)][string] $DataPath,
    [Parameter(Mandatory)][string] $OutputDirectory,
    [string] $Python = 'python'
)

& $Python -X utf8 (Join-Path $PSScriptRoot 'original_research.py') --study $StudyPath --data $DataPath --output $OutputDirectory
exit $LASTEXITCODE
