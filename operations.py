"""Operator-only daily snapshots and manual billing. No money is transferred."""
import argparse
from datetime import date, timedelta
import secrets
import server
import services

def invoice(db,space,amount,due,description):
    if not server.count(amount) or not amount or not server.text(description):
        raise ValueError("Invalid invoice")
    if not db.execute("SELECT id FROM spaces WHERE id=?",(space,)).fetchone():
        raise ValueError("Unknown workspace")
    uid=secrets.token_hex(8)
    db.execute("INSERT INTO invoices VALUES(?,?,?,?,NULL,?)",
               (uid,space,amount,due.isoformat(),description))
    server.event(db,dict(space=space,label="CLI"),"invoice "+uid)
    return uid

def settle(db,space,uid):
    if not db.execute("UPDATE invoices SET paid=? WHERE space=? AND id=? AND paid IS NULL",
                      (str(services.today()),space,uid)).rowcount:
        raise ValueError("Invoice missing or already settled")
    server.event(db,dict(space=space,label="CLI"),"paid "+uid)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    commands=parser.add_subparsers(dest="action",required=True)
    report=commands.add_parser("daily")
    report.add_argument("--day",type=date.fromisoformat,default=services.today()-timedelta(days=1))
    new=commands.add_parser("invoice")
    new.add_argument("space")
    new.add_argument("amount",type=int)
    new.add_argument("due",type=date.fromisoformat)
    new.add_argument("description")
    paid=commands.add_parser("paid")
    paid.add_argument("space")
    paid.add_argument("id")
    args=parser.parse_args()
    with server.database() as db:
        if args.action=="daily":
            print(services.create_reports(db,args.day))
        elif args.action=="invoice":
            print(invoice(db,args.space,args.amount,args.due,args.description))
        else:
            settle(db,args.space,args.id)
