"""Generate a daily snapshot for each published workspace."""
import argparse
from datetime import date, timedelta
import server
import services

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["daily"])
    parser.add_argument("--day",type=date.fromisoformat,default=services.today()-timedelta(days=1))
    args=parser.parse_args()
    with server.database() as db:
        print(services.create_reports(db,args.day))
