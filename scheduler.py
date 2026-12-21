"""Generate yesterday's report after midnight in Ulaanbaatar, restart-safe."""
from datetime import timedelta, datetime
import time, json, os
import logging
import services
import server

def sync_spend():
    if not os.getenv("APIFY_TOKEN") or os.getenv("APIFY_SYNC","1")!="1":
        return
    day=services.today().isoformat()
    for period in services.REPORT_PERIODS:
        with server.database() as db:
            if not db.execute("INSERT OR IGNORE INTO spend_runs VALUES(?,?,'running')",(day,period)).rowcount:
                continue
        try:
            result=services.mn_report(period)
            with server.database() as db:
                db.execute("INSERT OR REPLACE INTO spend_reports VALUES(?,?,?)",
                           (period,result["date"],json.dumps(result,ensure_ascii=False)))
                db.execute("UPDATE spend_runs SET state='ok' WHERE day=? AND period=?",(day,period))
        except Exception:
            logging.warning("No valid Apify report for %s",period)
            with server.database() as db:
                db.execute("UPDATE spend_runs SET state='failed' WHERE day=? AND period=?",(day,period))

def run():
    while True:
        now=datetime.now(services.UB)
        try:
            with server.database() as db:
                services.create_reports(db,now.date()-timedelta(days=1))
            sync_spend()
            next_run=(now+timedelta(days=1)).replace(hour=0,minute=5,second=0,microsecond=0)
            if (now.hour,now.minute)<(0,5):
                next_run-=timedelta(days=1)
            time.sleep(max(1,(next_run-datetime.now(services.UB)).total_seconds()))
        except Exception:
            logging.exception("Daily generation failed")
            time.sleep(300)

if __name__=="__main__":
    run()
