"""CPU-only Project Angel dispatcher. Application state never owns GPU leases."""
import fcntl
import json
import threading
from app.config import Config
from app.db import DB,now
from app.services.angel import Delegator


class Worker:
    def __init__(self,config):
        self.config,self.db=config,DB(config)
        self.stopping=threading.Event()
        self.delegator=Delegator(config,self.db)

    def run(self):
        with (self.config.data/'worker.lock').open('a+') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            while not self.stopping.is_set():
                readiness={'ready':True,'mode':'project_angel','gpu':None,'readiness_scope':'municipal_delegation'}
                try:self.delegator.once()
                except Exception:readiness['ready']=False
                with self.db.connect(True) as c:
                    c.execute('INSERT OR REPLACE INTO worker VALUES(1,?,?)',(now(),json.dumps(readiness)))
                self.stopping.wait(self.config.poll)
