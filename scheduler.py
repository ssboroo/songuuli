"""Generate yesterday's report after midnight in Ulaanbaatar, restart-safe."""
from datetime import timedelta, datetime
import time
import logging
import services
import server

def run():
    while True:
        now=datetime.now(services.UB)
        try:
            with server.database() as db:
                services.create_reports(db,now.date()-timedelta(days=1))
            next_run=(now+timedelta(days=1)).replace(hour=0,minute=5,second=0,microsecond=0)
            if (now.hour,now.minute)<(0,5):
                next_run-=timedelta(days=1)
            time.sleep(max(1,(next_run-datetime.now(services.UB)).total_seconds()))
        except Exception:
            logging.exception("Daily generation failed")
            time.sleep(300)

if __name__=="__main__":
    run()
