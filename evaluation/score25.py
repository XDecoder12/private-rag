"""Score frozen fresh25 retrieval results with reviewed passage labels."""
import csv
import json
import re
from pathlib import Path
from statistics import mean, median

OUT = Path("output")
MODELS = ("nomic","qwen3","bge-m3")
MANUAL = [119,151,217,249,282,313,419,453,493,602,636,673,47,49,52,62,64,67,71,73,80,96,132,142,155]
PAPERS = [
    {0},{0,10},{0,10},{0,21},{0,30},{27,32},{27},{28},{28,32},{33,34},
    {0,1,32,33},{0},{41,42},{41},{48},{41,54},{54},{56},{56},{56},
    {57},{60},{41},{41,54}
]
# Each group is one required fact. Alternatives within a regex are equivalent.
REPORT = [
    [r"610216"],[r"434 wells|wells drilled.{0,16}434"],[r"10335"],
    [r"1805 LKM|1803\.86 LKM"],[r"1000 scholarships"],
    [r"11 (?:new )?patent",r"14 patent"],[r"49320"],[r"Rajasthan",r"5 GW"],
    [r"1175 CSR"],[r"153 MW"],[r"5054"],[r"6867|6866\.84",r"(?:9 (?:new )?patent|patents filed in FY24: 9)"],
    [r"175\.7",r"wind"],[r"105257"],[r"3546"],
    [r"copyrights filed.{0,20}09|9 copyrights filed",r"patents filed.{0,20}13|13 patents filed"],
    [r"(seven|7) wind",r"288\.8"],[r"929 crore"],[r"10 patents",r"0?4 copyrights"],
    [r"300 MW ISTS"],[r"63(?:6|5\.85) million",r"48 Aspirational"],
    [r"723317",r"650402|655170"],[r"1000 scholarships",r"2000 scholarships"]
]

def read(kind):
    return json.loads((OUT / f"fresh25-{kind}.json").read_text(encoding="utf8"))

def rank(corpus,row,hits):
    n = row["number"]
    if corpus=="Manuals":
        groups=[{MANUAL[n-1]}]
    elif corpus=="Research":
        groups=[PAPERS[n-1]] if n<25 else [{0},{41,42}]
    else:
        if n>23:
            return None
        groups=REPORT[n-1]
        refs=row["reference"].split("; ")
    needed=set(range(len(groups)))
    for j,h in enumerate(hits,1):
        for k in list(needed):
            if isinstance(groups[k],set):
                ok=h["chunk_id"] in groups[k]
                if corpus=="Manuals":
                    ok=ok and h["filename"]==row["reference"][0]
                elif n==23:
                    ok=h["filename"]=="IJEMTpaper.pdf" and "Vol 10. No. 2" in h["text"]
            else:
                filename=refs[min(k,len(refs)-1)].split(":")[0]
                s=" ".join((h.get("text") or h.get("excerpt") or "").split())
                s=re.sub(r"(?<=\d),(?=\d)","",s)
                ok=h["filename"]==filename and re.search(r"(?<![\d.])(?:"+groups[k]+r")(?!\d)",s,re.I)
            if ok:
                needed.remove(k)
        if not needed:
            return j
    return 0

def merged():
    dense={(r["model"],r["number"]):r for r in read("dense")["results"]}
    for r in read("answers"):
        assert "error" not in r,r.get("error")
        d=dense[r["model"],r["number"]]
        assert d["query"]==r["question"]
        yield "Reports",dict(r,dense=d["hits"],hybrid=r["retrieved"],context=r["result"]["sources"])
    for c in ["LangChain","Research","Manuals"]:
        for r in read(c.lower()):
            yield c,r

def metrics(ranks,k=5):
    rs=[x for x in ranks if x is not None]
    return dict(n=len(rs),hits=sum(0<x<=k for x in rs),
                mrr=round(mean(1/x if 0<x<=k else 0 for x in rs),4))

def score():
    details=[]
    for corpus,r in merged():
        row={k:r[k] for k in ("model","number","category","question","expected","reference")}
        row["corpus"]=corpus
        for stage in ["dense","hybrid","context"]:
            hits=r[stage]
            if stage=="hybrid":
                hits=[h for h in hits if not h.get("is_adjacent_context")]
            row[stage]=rank(corpus,r,hits[:5])
        if corpus=="LangChain":
            row["context8"]=rank(corpus,r,r["context"][:8])
        if corpus=="Reports":
            row["answer"]=r["result"]["answer"]
            row["seconds"]=r["seconds"]
            row["retrieval_seconds"]=r["retrieval_seconds"]
            cited=[h for h in r["context"] if h.get("citation_used")]
            row["cited_pages"]=[h["page"] for h in cited]
            row["cited_support"]=bool(rank(corpus,r,cited))
        details.append(row)
    summary={}
    for c in ["Reports","LangChain","Research","Manuals","HR","MM"]:
        for model in MODELS:
            rows=[r for r in details if r["model"]==model and (r["corpus"]==c or
                  (r["corpus"]=="Manuals" and c in ("HR","MM") and r["category"].startswith("CDA" if c=="HR" else "MM")))]
            if rows:
                summary[c+" "+model]={s:metrics([r[s] for r in rows],8 if s=="context8" else 5)
                                     for s in ["dense","hybrid","context","context8"] if s in rows[0]}
    for model in MODELS:
        rows=[r for r in read("pages") if r["model"]==model]
        summary["Pages "+model]={k:round(mean(r[k] for r in rows),4)
             for k in ["hit1","hit3","hit5","hit10","mrr5","mrr10","recall5","precision5"]}
        summary["Pages "+model]["median_ms"]=median(r["total_ms"] for r in rows)
    return details,summary

if __name__=="__main__":
    details,summary=score()
    for name,d in summary.items():
        print(name,[(k,v["hits"],v["mrr"]) for k,v in d.items() if isinstance(v,dict)] or d["hit5"])
    assert len(set((r["corpus"],r["model"],r["number"]) for r in details))==len(details)==275
    with (OUT/"fresh25-details.csv").open("w",encoding="utf-8-sig",newline="") as file:
        w=csv.DictWriter(file,fieldnames=list(dict.fromkeys(k for r in details for k in r)))
        w.writeheader()
        w.writerows(details)
    (OUT/"fresh25-summary.json").write_text(json.dumps(summary,indent=2),encoding="utf8")
