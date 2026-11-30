"""Typed, non-secret transport admission evidence; never infer dispatch from text."""
import math,time

class ProviderCooldown(ConnectionError):
    def __init__(self,retry_not_before_epoch,dispatch_count=0,category='network',subtype=None):
        if type(dispatch_count) is not int or dispatch_count<0:raise ValueError('Invalid dispatch count')
        if not isinstance(retry_not_before_epoch,(int,float)) or not math.isfinite(retry_not_before_epoch):raise ValueError('Invalid retry deadline')
        if category not in ('network','account','quota'):raise ValueError('Invalid cooldown category')
        if subtype not in (None,'rate_limit'):raise ValueError('Invalid cooldown subtype')
        if subtype=='rate_limit' and category!='account':raise ValueError('Rate limit cooldown must be account category')
        self.subtype=subtype
        self.retry_not_before_epoch=float(retry_not_before_epoch)
        self.dispatch_count=dispatch_count
        self.category=category
        delay=max(1,math.ceil(self.retry_not_before_epoch-time.time()))
        super().__init__('Configured accounts are temporarily in '+category+' cooldown; respect Retry-After: '+str(delay))

    @property
    def no_model_request_dispatch(self):
        return self.dispatch_count==0


class ProviderRetryLimit(RuntimeError):
    """The persisted logical request already spent its HTTP 429 dispatch cap."""
    def __init__(self,dispatch_count,limit):
        self.dispatch_count=dispatch_count
        self.limit=limit
        super().__init__('Provider HTTP 429 dispatch cap reached ('+str(dispatch_count)+'/'+str(limit)+'); saved request retained')
