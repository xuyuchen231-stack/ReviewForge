param(
 [Parameter(Mandatory=$true)][string]$JobDirectory,
 [Parameter(Mandatory=$true)][string]$WorkerScript,
 [string]$Python='C:\Users\10078\AppData\Local\Programs\Python\Python310\python.exe',
 [string]$SupervisorScript=''
)
$ErrorActionPreference='Stop'
$jobPath=(Resolve-Path -LiteralPath $JobDirectory).Path
$workerPath=(Resolve-Path -LiteralPath $WorkerScript).Path
$supervisorPath=if ($SupervisorScript) { (Resolve-Path -LiteralPath $SupervisorScript).Path } else { Join-Path $PSScriptRoot 'background_worker.py' }
$hasher=[System.Security.Cryptography.SHA256]::Create()
$suffix=([BitConverter]::ToString($hasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($jobPath)))).Replace('-','').Substring(0,16)
$taskName='ReviewForge-Background-'+$suffix
$service=New-Object -ComObject 'Schedule.Service'
$service.Connect()
$folder=$service.GetFolder('\')
try { $existing=$folder.GetTask($taskName) } catch { $existing=$null }
if ($existing -and $existing.State -eq 4) { throw 'This job already has a running background task.' }
$task=$service.NewTask(0)
$task.RegistrationInfo.Description='User-authorized one-shot ReviewForge continuation; no shutdown or automatic retry.'
$task.Principal.UserId=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$task.Principal.LogonType=3
$task.Settings.Enabled=$true
$task.Settings.MultipleInstances=2
$task.Settings.ExecutionTimeLimit='PT0S'
$task.Settings.DisallowStartIfOnBatteries=$false
$task.Settings.StopIfGoingOnBatteries=$false
$task.Settings.AllowDemandStart=$true
$action=$task.Actions.Create(0)
$action.Path=$Python
$action.Arguments='-X utf8 -u "'+$supervisorPath+'" --job "'+$jobPath+'" --script "'+$workerPath+'"'
$action.WorkingDirectory=$jobPath
$registered=$folder.RegisterTaskDefinition($taskName,$task,6,$null,$null,3,$null)
$null=$registered.Run($null)
[pscustomobject]@{TaskName=$taskName;JobDirectory=$jobPath;Worker=$workerPath}
