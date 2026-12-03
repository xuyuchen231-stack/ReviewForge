"""Public research cooldowns are waits in the same worker, not new jobs."""
import time
from reviewforge import atomic_json


class ResearchCooldown(RuntimeError):
    def __init__(self,retry_not_before_epoch,message='Research API cooldown'):
        self.retry_not_before_epoch=float(retry_not_before_epoch)
        super().__init__(message)


def wait_until(retry_not_before_epoch,status_path,clock=time.time,sleep=time.sleep):
    target=float(retry_not_before_epoch)
    atomic_json(status_path,{'status':'WAITING_RESEARCH_COOLDOWN','retry_not_before_epoch':target,
        'same_worker':True,'requests_sent_while_waiting':0,'budgets_reset':False})
    while clock()<target:sleep(min(30,target-clock()))
