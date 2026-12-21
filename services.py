"""External data adapters and daily reports. No secrets are returned to clients."""
import os
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import re
import httpx
from fastapi import HTTPException

UB = timezone(timedelta(hours=8))
VERDICTS = ("Нотлогдсон", "Няцаагдсан", "Хэсэгчлэн үнэн", "Баримт дутуу")

def today():
    return datetime.now(UB).date()

def daily(data, day):
    rows = [a for a in data["ads"] if a[2] == str(day)]
    previous = [a for a in data["ads"] if a[2] == str(day - timedelta(days=1))]
    by_name, by_network = Counter(), Counter()
    for item in rows:
        by_name[item[0]] += item[3]
        by_network[item[1]] += item[3]
    amount = sum(by_name.values())
    prior = sum(a[3] for a in previous)
    return dict(day=str(day), ads=len(rows), total=amount if rows else None,
                previous=prior if previous else None,
                change=round(100*(amount-prior)/prior, 1) if prior and rows else None,
                candidates=by_name.most_common(), networks=by_network.most_common(),
                known=sum(len(a)==12 and bool(a[7]) for a in rows),
                checks=sum(c[0]==str(day) for c in data.get("checks",[])))

def create_reports(db, day):
    result=0
    for row in db.execute("""SELECT s.id,s.published,v.body FROM spaces s JOIN versions v
             ON v.space=s.id AND v.rev=s.published""").fetchall():
        body=json.dumps(daily(json.loads(row["body"]),day),ensure_ascii=False)
        db.execute("INSERT OR REPLACE INTO daily VALUES(?,?,?,?)",
                   (row["id"],row["published"],str(day),body))
        result+=1
    return result

def amount(value):
    try:
        x=Decimal(str(value))
        if x.is_finite() and 0<=x<=10**12:
            return float(x)
    except InvalidOperation:
        pass
    return None

def normalize(raw):
    identifier=str(raw.get("id",""))
    if not re.fullmatch(r"[0-9]{1,40}",identifier):
        return None
    price=raw.get("spend") or {}
    currency=raw.get("currency") or ""
    return dict(id=identifier, url="https://www.facebook.com/ads/library/?id="+identifier,
                page=str(raw.get("page_name") or "—"),payer=str(raw.get("bylines") or "—"),
                start=str(raw.get("ad_delivery_start_time") or "")[:10],
                currency=currency if re.fullmatch("[A-Z]{3}",currency) else "—",
                low=amount(price.get("lower_bound")),high=amount(price.get("upper_bound")))

def meta_ads(query):
    token=os.getenv("META_ACCESS_TOKEN")
    version=os.getenv("META_GRAPH_VERSION","v27.0")
    if not token or not re.fullmatch(r"v[0-9]+\.[0-9]+",version):
        raise HTTPException(503)
    params=dict(ad_reached_countries='["MN"]',ad_type="POLITICAL_AND_ISSUE_ADS",
                ad_active_status="ALL",search_terms=query,limit=100,
                fields="id,page_name,bylines,ad_delivery_start_time,spend,currency")
    found={}
    try:
        for _ in range(5):
            res=httpx.get("https://graph.facebook.com/"+version+"/ads_archive",
                          params=params,headers={"Authorization":"Bearer "+token},timeout=12)
            res.raise_for_status()
            response=res.json()
            for record in response["data"]:
                item=normalize(record)
                if item and item["start"].startswith(("2027-01","2027-02")):
                    found[item["id"]]=item
            paging=response.get("paging",{})
            if not paging.get("next"):
                return {"ads":list(found.values()),"partial":False}
            params["after"]=paging["cursors"]["after"]
    except (httpx.HTTPError,KeyError,ValueError,TypeError,AttributeError):
        raise HTTPException(502) from None
    return {"ads":list(found.values()),"partial":True}

def analysis(data):
    key=os.getenv("OPENAI_API_KEY")
    if not key:
        raise HTTPException(503)
    # Never send names, ad text, external URLs or reports to the model.
    summary={"count":len(data["ads"]),"platforms":{}}
    for a in data["ads"]:
        metrics=summary["platforms"].setdefault(a[1],{"ads":0,"MNT":0,"with_impressions":0})
        metrics["ads"]+=1
        metrics["MNT"]+=a[3]
        metrics["with_impressions"]+=int(len(a)==12 and bool(a[7]))
    if not summary["count"]:
        raise HTTPException(422)
    body=dict(model=os.getenv("OPENAI_MODEL","gpt-4.1-mini"),store=False,max_output_tokens=650,
              instructions=("Монгол хэлээр 3 товч өгүүлбэрт платформын зардлын ялгаа, "
                            "өгөгдлийн хамралт, дутуу мэдээллийг тайлбарла. "
                            "Зөвхөн өгсөн дүнг ашигла. Сурталчилгааны зөвлөмж, шалтгаан, "
                            "саналын дүн, хүмүүсийн хандлагын тухай таамаг бүү гарга."),
              input=json.dumps(summary))
    try:
        res=httpx.post("https://api.openai.com/v1/responses",json=body,
                       headers={"Authorization":"Bearer "+key},timeout=35)
        res.raise_for_status()
        result=res.json()
        if result.get("status")!="completed":
            raise ValueError
        answer=" ".join(x["text"] for m in result["output"] for x in m.get("content",[])
                        if x.get("type")=="output_text")
        if not answer.strip():
            raise ValueError
        return {"text":answer,"input":summary}
    except (httpx.HTTPError,KeyError,ValueError,TypeError,AttributeError):
        raise HTTPException(502) from None
