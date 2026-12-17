param(
 [string]$JobDirectory,
 [string]$Topic,
 [string[]]$LiteraturePath=@(),
 [string]$ManuscriptPath,
 [string]$EnvFile,
 [switch]$Check,
 [switch]$SearchOnly,
 [string]$SearchPlan,
 [string]$CompareSearch,
 [switch]$Foreground,
 [string]$Python=''
)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$launcher=Join-Path $PSScriptRoot 'standalone_launcher.py'

if ($Python) {
 if (Test-Path -LiteralPath $Python) { $pythonExecutable=(Resolve-Path -LiteralPath $Python).Path }
 else { $pythonExecutable=(Get-Command -Name $Python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source }
} else {
 $pythonCommand=Get-Command py -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
 if ($pythonCommand) {
  $interpreterJson=& $pythonCommand.Source -3 -X utf8 -c 'import json,sys;print(json.dumps(sys.executable))'
  if ($LASTEXITCODE -ne 0) { throw 'Python 3 is unavailable.' }
  $pythonExecutable=$interpreterJson | ConvertFrom-Json
 } else {
  $pythonExecutable=(Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
 }
}

if (($SearchOnly -or $SearchPlan) -and (-not $Topic)) { throw 'Search requires -Topic.' }
if ($CompareSearch -and (-not $SearchOnly)) { throw 'Use -CompareSearch with -SearchOnly.' }
if ($SearchOnly -and $Check) { throw 'Choose -Check or -SearchOnly.' }
if ($Topic) {
 if (-not $JobDirectory) {
  $sha=[System.Security.Cryptography.SHA256]::Create()
  $identity=$Topic+'|'+($LiteraturePath -join '|')+'|'+$ManuscriptPath
  $suffix=([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($identity)))).Replace('-','').Substring(0,16)
  $JobDirectory=Join-Path (Join-Path (Get-Location).Path 'ReviewForgeRuns') ('review-'+$suffix)
 }
 $jobPath=[IO.Path]::GetFullPath($JobDirectory)
 $freshLauncher=Join-Path $PSScriptRoot 'fresh_launcher.py'
 $arguments=@('-B','-X','utf8',$freshLauncher,'prepare','--job-directory',$jobPath,'--topic',$Topic)
 foreach ($item in $LiteraturePath) { $arguments+=@('--literature-path',$item) }
 if ($ManuscriptPath) { $arguments+=@('--manuscript-path',$ManuscriptPath) }
 if ($EnvFile) { $arguments+=@('--env-file',$EnvFile) }
 if ($SearchPlan) { $arguments+=@('--search-plan',$SearchPlan) }
 if ($SearchOnly) {
  $searchArguments=@('-B','-X','utf8',(Join-Path $PSScriptRoot 'review_search.py'),'--job-directory',$jobPath,'--topic',$Topic)
  foreach ($item in $LiteraturePath) { $searchArguments+=@('--literature-path',$item) }
  if ($ManuscriptPath) { $searchArguments+=@('--manuscript-path',$ManuscriptPath) }
  if ($SearchPlan) { $searchArguments+=@('--search-plan',$SearchPlan) }
  if ($CompareSearch) { $searchArguments+=@('--compare-search',$CompareSearch) }
  & $pythonExecutable @searchArguments
  $searchExit=$LASTEXITCODE
  exit $searchExit
 }
 $raw=& $pythonExecutable @arguments
 if ($LASTEXITCODE -ne 0) { throw '新任务未启动，请检查输入路径或保留的检查点。' }
 $prepared=$raw | ConvertFrom-Json
 if ($Check) { $prepared | ConvertTo-Json -Depth 8; exit 0 }
 if ($prepared.status -eq 'COMPLETED') {
  Write-Host '新综述已完成，直接返回经过核验的文件，不再发送 API 请求。'
  $prepared.outputs | Format-List
  exit 0
 }
 if ($prepared.status -eq 'RUNNING') { Write-Host '该新综述正在运行，不会重复启动。'; exit 0 }
 if ($Foreground) {
  & $pythonExecutable -B -X utf8 $prepared.worker_script
  exit $LASTEXITCODE
 }
 & (Join-Path $PSScriptRoot 'start_background.ps1') -JobDirectory $prepared.launch_directory -WorkerScript $prepared.worker_script -Python $pythonExecutable -SupervisorScript $prepared.supervisor_script
 Write-Host '新综述后台流程已启动：检索、写作、审核、翻译和导出。相同主题及路径再次运行会接续原任务。'
 Write-Host ('检查点目录：'+$jobPath)
 exit 0
}
if (-not $JobDirectory) { throw '请提供 -Topic 新建综述，或用 -JobDirectory 接续已有任务。' }
$jobPath=(Resolve-Path -LiteralPath $JobDirectory).Path

function Invoke-LauncherJson([string]$Action) {
 $raw=& $pythonExecutable -B -X utf8 $launcher $Action --job-directory $jobPath
 if ($LASTEXITCODE -ne 0) { throw 'ReviewForge could not prepare this task. Check the reported missing inputs or preserved checkpoint.' }
 return ($raw | ConvertFrom-Json)
}

function Show-Completed($Result) {
 Write-Host 'ReviewForge - 任务已完成，直接使用现有结果，不重复请求 API。'
 [pscustomobject]@{
  Status='COMPLETED'
  EnglishPDF=$Result.outputs.'Review_EN_Final.pdf'
  ChinesePDF=$Result.outputs.'Review_ZH_Final.pdf'
  OverleafSource=$Result.outputs.'Overleaf_EN_ZH_Final.zip'
 } | Format-List
}

$plan=Invoke-LauncherJson 'plan'
if ($plan.status -eq 'COMPLETED') { Show-Completed $plan; exit 0 }
if ($Check) { $plan | ConvertTo-Json -Depth 6; exit 0 }
if ($plan.status -eq 'RUNNING') { Write-Host '任务正在运行，不会重复启动。'; exit 0 }
if ($Foreground) {
 & $pythonExecutable -B -X utf8 $launcher run --job-directory $jobPath
 exit $LASTEXITCODE
}

$prepared=Invoke-LauncherJson 'prepare'
if ($prepared.status -eq 'COMPLETED') { Show-Completed $prepared; exit 0 }
if ($prepared.status -eq 'RUNNING') { Write-Host '任务正在运行，不会重复启动。'; exit 0 }
if ($prepared.status -ne 'PREPARED') { throw 'This task is not ready to run; no model request was made.' }
& (Join-Path $PSScriptRoot 'start_background.ps1') -JobDirectory $prepared.launch_directory -WorkerScript $prepared.worker_script -Python $pythonExecutable -SupervisorScript $prepared.supervisor_script
Write-Host '后台任务已启动；同一命令可再次检查或接续原检查点。'
