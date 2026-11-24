"""One-shot worker supervision; launch through Windows Task Scheduler, not a chat child.

Never restarts a failed provider request. Workspace locks remain authoritative.
Only PID/exit/activity metadata is exposed in status; output stays local.
"""
import argparse,json,os,subprocess,sys,time
from pathlib import Path

def write_state(path,state):
 tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(state,indent=2),encoding='utf-8');os.replace(tmp,path)

def supervise(job,script,interval=15):
 job=Path(job).resolve();script=Path(script).resolve();job.mkdir(parents=True,exist_ok=True)
 from autonomous_review import RunLock
 with RunLock(job/'background.lock'):
  state={'status':'STARTING','supervisor_pid':os.getpid(),'started_epoch':time.time(),'worker_launches':0,'script':str(script)}
  status=job/'background_state.json';write_state(status,state)
  try:
   with (job/'background.stdout.log').open('ab',buffering=0) as out,(job/'background.stderr.log').open('ab',buffering=0) as err:
    env={**os.environ,'PYTHONUTF8':'1','PYTHONUNBUFFERED':'1'}
    worker=subprocess.Popen([sys.executable,'-X','utf8','-u',str(script)],cwd=job,stdin=subprocess.DEVNULL,stdout=out,stderr=err,env=env)
    state.update(status='RUNNING',worker_pid=worker.pid,worker_launches=1)
    while True:
     code=worker.poll();state.update(heartbeat_epoch=time.time())
     try:state['stdout_bytes']=(job/'background.stdout.log').stat().st_size
     except OSError:state['telemetry_errors']=state.get('telemetry_errors',0)+1
     if code is not None:
      state.update(status='EXITED' if code==0 else 'EXITED_WITH_ERROR',returncode=code,ended_epoch=time.time())
      for attempt in range(3):
       try:write_state(status,state);return code
       except OSError:
        if attempt==2:raise
        time.sleep(interval)
     try:write_state(status,state)
     except OSError:
      # Telemetry is not child termination. Keep the lock and the same worker.
      state['telemetry_errors']=state.get('telemetry_errors',0)+1
     time.sleep(interval)
  except BaseException as exc:
   state.update(status='SUPERVISOR_ERROR',error_type=type(exc).__name__,ended_epoch=time.time());write_state(status,state);raise

if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--job',type=Path,required=True);parser.add_argument('--script',type=Path,required=True);args=parser.parse_args()
 raise SystemExit(supervise(args.job,args.script))
