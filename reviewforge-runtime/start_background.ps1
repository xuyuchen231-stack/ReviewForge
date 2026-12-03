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

# The Task Scheduler action was returning success while its interactive task
# exited with STATUS_CONTROL_C_EXIT before producing a worker heartbeat. Start
# the same lock-owning supervisor as a detached hidden process instead. The
# Python RunLock remains authoritative; these process checks are an early,
# human-readable duplicate guard and tolerate stale PID metadata.
$statePath=Join-Path $jobPath 'background_state.json'
if (Test-Path -LiteralPath $statePath) {
 $state=Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
 foreach ($candidatePid in @($state.supervisor_pid,$state.worker_pid)) {
  if ($candidatePid -and [int]$candidatePid -gt 0) {
   $candidate=Get-CimInstance Win32_Process -Filter ('ProcessId = '+[int]$candidatePid) -ErrorAction SilentlyContinue
   if ($candidate -and $candidate.Name -match '^python(w)?\.exe$' -and $candidate.CommandLine -and
       $candidate.CommandLine.IndexOf($jobPath,[StringComparison]::OrdinalIgnoreCase) -ge 0) {
    throw 'This job already has a live ReviewForge worker; refusing a duplicate start.'
   }
  }
 }
}

# Also recognize a still-running legacy scheduled task for this exact launch.
$hasher=[System.Security.Cryptography.SHA256]::Create()
$digest=[BitConverter]::ToString($hasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($jobPath)))
$suffix=$digest.Replace('-','').Substring(0,16)
$taskName='ReviewForge-Background-'+$suffix
try {
 $service=New-Object -ComObject 'Schedule.Service'
 $service.Connect()
 $existing=$service.GetFolder([string][char]92).GetTask($taskName)
 if ($existing.State -eq 4) { throw 'This job already has a running legacy background task.' }
} catch [System.IO.FileNotFoundException] {
 # No legacy task exists. A previous completed/aborted task is safe to replace.
} finally {
 if ($hasher) { $hasher.Dispose() }
}

$arguments=@('-X','utf8','-u',('"'+$supervisorPath+'"'),'--job',('"'+$jobPath+'"'),'--script',('"'+$workerPath+'"'))
$supervisorOut=Join-Path $jobPath 'supervisor.stdout.log'
$supervisorErr=Join-Path $jobPath 'supervisor.stderr.log'
$process=Start-Process -FilePath $Python -ArgumentList $arguments -WorkingDirectory $jobPath -WindowStyle Hidden -PassThru `
 -RedirectStandardOutput $supervisorOut -RedirectStandardError $supervisorErr
Start-Sleep -Milliseconds 1000
$process.Refresh()
if ($process.HasExited) {
 $detail=''
 if (Test-Path -LiteralPath $supervisorErr) { $detail=(Get-Content -LiteralPath $supervisorErr -Raw).Trim() }
 throw ('Detached supervisor exited during startup. Check supervisor.stderr.log. '+$detail)
}
[pscustomobject]@{SupervisorPid=$process.Id;JobDirectory=$jobPath;Worker=$workerPath;Status='DETACHED_SUPERVISOR_STARTED'} | ConvertTo-Json -Compress
