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
                known=sum(len(a)>=12 and bool(a[7]) for a in rows),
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
    platforms=[name for name in ("Facebook","Instagram")
               if name.lower() in [str(x).lower() for x in (raw.get("publisher_platforms") or [])]]
    return dict(id=identifier, platforms=platforms, url="https://www.facebook.com/ads/library/?id="+identifier,
                page=str(raw.get("page_name") or "—"),payer=str(raw.get("bylines") or "—"),
                start=str(raw.get("ad_delivery_start_time") or "")[:10],
                currency=currency if re.fullmatch("[A-Z]{3}",currency) else "—",
                low=amount(price.get("lower_bound")),high=amount(price.get("upper_bound")))

def apify_ads(query,token):
    payload=dict(search_queries=[query],countries=["MN"],active_status="all",
                 ad_type="political_and_issue_ads",include_ad_details=True,
                 date_from="2027-01-01",date_to="2027-02-28",max_ads_per_source=100)
    try:
        response=httpx.post(
            "https://api.apify.com/v2/acts/codepoetry~facebook-ad-library-scraper/run-sync-get-dataset-items",
            headers={"Authorization":"Bearer "+token},
            params={"timeout":180,"maxTotalChargeUsd":"0.06"},json=payload,timeout=210)
        response.raise_for_status()
        rows=response.json()
        if not isinstance(rows,list):
            raise ValueError()
        found={}
        skipped=0
        for row in rows:
            spend=row.get("spend") or {}
            item=normalize(dict(id=row.get("ad_archive_id"),page_name=row.get("page_name"),
                bylines=row.get("byline"),ad_delivery_start_time=row.get("start_date"),
                publisher_platforms=row.get("publisher_platforms"),
                currency=spend.get("currency") or row.get("currency"),
                spend=dict(lower_bound=spend.get("lower_bound",spend.get("lower")),
                           upper_bound=spend.get("upper_bound",spend.get("upper")))))
            if not item or not re.fullmatch(r"2027-0[12]-[0-9]{2}",item["start"]):
                skipped+=1
                continue
            found[item["id"]]=item
        return dict(provider="Apify",ads=list(found.values()),partial=len(rows)>=100 or bool(skipped))
    except (httpx.HTTPError,ValueError,TypeError,AttributeError,KeyError):
        raise HTTPException(502) from None

def meta_ads(query):
    if os.getenv("APIFY_TOKEN"):
        return apify_ads(query,os.environ["APIFY_TOKEN"])
    token=os.getenv("META_ACCESS_TOKEN")
    version=os.getenv("META_GRAPH_VERSION","v27.0")
    if not token or not re.fullmatch(r"v[0-9]+\.[0-9]+",version):
        raise HTTPException(503)
    params=dict(ad_reached_countries='["MN"]',ad_type="POLITICAL_AND_ISSUE_ADS",
                ad_active_status="ALL",search_terms=query,limit=100,
                fields="id,page_name,bylines,ad_delivery_start_time,spend,currency,publisher_platforms",
                ad_delivery_date_min="2027-01-01",ad_delivery_date_max="2027-02-28")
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
    except (ImportError,httpx.HTTPError,KeyError,ValueError,TypeError,AttributeError):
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
        metrics["with_impressions"]+=int(len(a)>=12 and bool(a[7]))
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
    except (ImportError,httpx.HTTPError,KeyError,ValueError,TypeError,AttributeError):
        raise HTTPException(502) from None

def video_reference(link):
    """Convert a supported public video link to a provider-owned canonical URL."""
    from urllib.parse import urlsplit, parse_qs
    parsed=urlsplit(link)
    if parsed.scheme!="https" or parsed.username or parsed.password or parsed.port:
        raise HTTPException(422)
    host=parsed.hostname
    ident=None
    if host in ("youtube.com","www.youtube.com","m.youtube.com"):
        if parsed.path=="/watch":
            ident=parse_qs(parsed.query).get("v",[""])[0]
        elif parsed.path.startswith(("/shorts/","/live/")):
            ident=parsed.path.split("/")[2]
    elif host=="youtu.be":
        ident=parsed.path.strip("/")
    elif host in ("www.tiktok.com","tiktok.com"):
        path=parsed.path.rstrip("/")
        if re.fullmatch(r"/@[a-zA-Z0-9._]{1,50}/video/[0-9]{5,30}",path):
            return ("TikTok","https://www.tiktok.com"+path,path.split("/")[-1])
    if ident and re.fullmatch(r"[a-zA-Z0-9_-]{11}",ident):
        return ("YouTube","https://www.youtube.com/watch?v="+ident,ident)
    raise HTTPException(422)

def video_metadata(link):
    provider,canonical,identifier=video_reference(link)
    key=os.getenv("YOUTUBE_API_KEY")
    result={"platform":provider,"url":canonical,"statistics":{}}
    try:
        if provider=="YouTube" and key:
            response=httpx.get("https://www.googleapis.com/youtube/v3/videos",
                params={"part":"snippet,statistics","id":identifier},
                headers={"X-Goog-Api-Key":key},timeout=12)
            response.raise_for_status()
            items=response.json()["items"]
            if not items:
                raise HTTPException(404)
            item=items[0]
            snippet=item["snippet"]
            result.update(title=snippet["title"],author=snippet["channelTitle"])
            for field in ("viewCount","likeCount","commentCount"):
                value=item.get("statistics",{}).get(field)
                if isinstance(value,str) and value.isdigit():
                    result["statistics"][field]=int(value)
        else:
            endpoint={"TikTok":"https://www.tiktok.com/oembed","YouTube":"https://www.youtube.com/oembed"}[provider]
            response=httpx.get(endpoint,params={"url":canonical,"format":"json"},timeout=12)
            response.raise_for_status()
            item=response.json()
            if not (item.get("author_name") or item.get("title") or
                    (provider=="TikTok" and item.get("type")=="video" and item.get("embed_product_id"))):
                raise ValueError
            result.update(title=str(item.get("title") or "Гарчиг ирээгүй")[:500],
                          author=str(item.get("author_name") or "Зохиогчийн мэдээлэл ирээгүй")[:200])
        return result
    except (ImportError,httpx.HTTPError,KeyError,ValueError,TypeError,AttributeError):
        raise HTTPException(502) from None

REPORT_PERIODS=("yesterday","last_90_days")

def mn_report(period):
    """Read only public advertiser rows. Keep Meta's small-spend ceiling explicit."""
    token=os.getenv("APIFY_TOKEN")
    if not token or period not in REPORT_PERIODS:
        raise HTTPException(503)
    try:
        response=httpx.post(
            "https://api.apify.com/v2/acts/automation_craft~meta-ad-spend-scraper/run-sync-get-dataset-items",
            headers={"Authorization":"Bearer "+token},
            params={"timeout":180,"maxTotalChargeUsd":"0.03"},
            json=dict(mode="advertisers",countries=["MN"],timePreset=period,maxRows=50,sortBy="spend"),
            timeout=210)
        response.raise_for_status()
        records=response.json()
        if not isinstance(records,list):
            raise ValueError()
        found={}
        dates=set()
        for r in records:
            if r.get("type")!="advertiser":
                continue
            d=datetime.strptime(r["reportDate"],"%Y-%m-%d").date()
            value=amount(r["amountSpent"])
            cap=r["amountSpentIsUpperBound"]
            if (r["country"]!="MN" or r["timePreset"]!=period or d>today()
                or not re.fullmatch("[A-Z]{3}",r["currency"]) or type(cap)!=bool
                or value is None or isinstance(r["amountSpent"],bool)
                or type(r["numberOfAds"])!=int or r["numberOfAds"]<1
                or not isinstance(r["pageName"],str) or not r["pageName"].strip()
                or not re.fullmatch(r"[0-9]+",str(r["pageId"]))):
                raise ValueError()
            dates.add(d.isoformat())
            page=str(r["pageId"])
            payer=str(r.get("disclaimer") or "")[:500]
            name=r["pageName"][:500]
            key=(page,name,payer,r["currency"])
            row=dict(pageId=page,page=name,payer=payer,amount=value,upper=cap,
                     currency=r["currency"],ads=r["numberOfAds"])
            if key in found and found[key]!=row:
                raise ValueError()
            found[key]=row
        if len(dates)!=1:
            raise ValueError()
        return dict(period=period,date=dates.pop(),rows=list(found.values())[:50])
    except (httpx.HTTPError,KeyError,ValueError,TypeError,AttributeError):
        raise HTTPException(502) from None
