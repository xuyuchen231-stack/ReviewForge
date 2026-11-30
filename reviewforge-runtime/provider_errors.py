"""Typed, non-secret transport admission evidence; never infer dispatch from text."""
import math,time

class ProviderCooldown(ConnectionError):
    def __init__(self,retry_not_before_epoch,dispatch_count=0,category='network'):
        if type(dispatch_count) is not int or dispatch_count<0:raise ValueError('Invalid dispatch count')
        if not isinstance(retry_not_before_epoch,(int,float)) or not math.isfinite(retry_not_before_epoch):raise ValueError('Invalid retry deadline')
        if category not in ('network','account','quota'):raise ValueError('Invalid cooldown category')
        self.retry_not_before_epoch=float(retry_not_before_epoch)
        self.dispatch_count=dispatch_count
        self.category=category
        delay=max(1,math.ceil(self.retry_not_before_epoch-time.time()))
        super().__init__('Configured accounts are temporarily in '+category+' cooldown; respect Retry-After: '+str(delay))

    @property
    def no_model_request_dispatch(self):
        return self.dispatch_count==0
