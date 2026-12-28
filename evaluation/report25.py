"""Create the benchmark report after grading and scoring."""
import csv, json
from pathlib import Path
from statistics import median
from xml.sax.saxutils import escape

from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph

out=Path("output")
stats=json.loads((out/"fresh25-summary.json").read_text())
data=list(csv.DictReader((out/"fresh25-details.csv").open(encoding="utf-8-sig")))
for name,file in [("Body","segoeui"),("Bold","segoeuib")]:
    pdfmetrics.registerFont(TTFont(name,"C:/Windows/Fonts/"+file+".ttf"))
pdf=Canvas(str(out/"pdf/fresh25-combined.pdf"),pagesize=(640,880))
pdf.setTitle("Local RAG benchmark | 75 new questions")
navy="#142F49"
teal="#006956"
gray="#496078"
light="#EDF4F6"
models=["nomic","qwen3","bge-m3"]
names=["Nomic","Qwen3 0.6B","BGE-M3"]
def box(x,y,w,h,color):
    pdf.setFillColor(HexColor(color))
    pdf.rect(x,880-y-h,w,h,fill=1,stroke=0)

def text(x,y,s,size=10,col=navy,bold=False):
    pdf.setFillColor(HexColor(col))
    pdf.setFont("Bold" if bold else "Body",size)
    pdf.drawString(x,880-y,str(s))

def para(y,s,x=36,w=568,size=10,maxheight=72):
    p=Paragraph(escape(s),ParagraphStyle("p",fontName="Body",fontSize=size,leading=size*1.28,textColor=HexColor(navy)))
    h=p.wrap(w,800)[1]
    assert h<=maxheight,(h,s)
    p.drawOn(pdf,x,880-y-h)
    return y+h

def start(title,sub):
    text(36,36,"PRIVATE RAG    /    EVALUATION                                       18 DEC 2026",9,teal,True)
    text(36,80,title,24,navy,True)
    para(96,sub,size=10)
    box(36,839,568,1,light)
    text(36,859,"LOCAL CORPUS     /     75 QUESTIONS     /     11 CONFIGURATIONS",8,gray,True)
    text(583,859,f"{pdf.getPageNumber():02}",9,teal,True)

def table(y,rows,widths,h=25,size=9.3):
    assert sum(widths)==568
    for i,row in enumerate(rows):
        box(36,y,568,h,navy if not i else light if i%2 else "#FFFFFF")
        x=36
        for j,(val,w) in enumerate(zip(row,widths)):
            font="Bold" if not i or not j else "Body"
            assert pdfmetrics.stringWidth(str(val),font,size)<w-8,(val,w)
            text(x+6,y+h*.64,val,size,"#FFFFFF" if not i else navy,font=="Bold")
            x+=w
        y+=h
    return y

def pair(s):
    return f"{s['hits']}/{s['n']}   |   {s['mrr']:.3f}"

def label(c,m):
    return c+" / "+names[models.index(m)]

start("Which pipeline found the evidence?",
      "Each corpus has 25 new questions. The table shows complete evidence in the first five passages and how early it appeared. Two report questions test abstention and are scored separately.")
rows=[["Pipeline and embedding","Dense","Hybrid","Answer context"]]
for c in ["Reports","LangChain","Research","Manuals"]:
    for m in models:
        if c+" "+m in stats:
            scores=stats[c+" "+m]
            rows.append([label(c,m)]+[pair(scores[k]) for k in ["dense","hybrid","context"]])
text(36,163,"Hit@5 count   |   MRR@5",12,teal,True)
table(176,rows,[181,129,129,129],26,10)
text(36,525,"How to read the scores",14,teal,True)
para(540,"Hit@5 counts questions with every required fact in the first five passages. MRR@5 averages 1 divided by the first rank that completes the evidence, with zero for a miss. A two-part answer completed at rank 4 earns 0.25.")
para(599,"Answer context measures what reaches the generator. The standard report pipeline filters evidence and can add nearby passages. LangChain v2 selects its own context. Research passes hybrid results directly to the generator. Manuals append neighbouring chunks after the five anchors.")
text(36,674,"What to use for this question set",14,teal,True)
para(690,"Reports  /  LangChain with Qwen3 retrieved both scholarship counts but missed the comparison of training hours. Its context covered 22 of the 23 answerable questions.")
para(739,"Research  /  BGE-M3 hybrid covered 24 of 25 questions. All three missed the cross-paper question. Each retrieved the field name but missed the first author of the MHD paper.")
para(786,"Manuals  /  Qwen3 and BGE-M3 hybrid both covered 24 of 25. Qwen3 usually completed the evidence earlier. The difference is small on this sample.")
pdf.showPage()
start("Matched comparisons","All report paths used the same questions. Each manual query searched its assigned document in temporary indexes built from 1,552 shared chunks.")
text(36,154,"Report answer context",13,teal,True)
rows=[["Path","Hit@5  |  MRR@5","Hit@8  |  MRR@8","Gain at five"]]
for c in ["Reports","LangChain"]:
    for m in models:
        if c+" "+m not in stats:continue
        s=stats[c+" "+m]
        delta=s["context"]["hits"]-stats["Reports "+m]["context"]["hits"]
        rows.append([label(c,m),pair(s["context"]),pair(s["context8"]) if "context8" in s else "—",
                     f"{delta:+} questions" if c=="LangChain" else "Baseline"])
table(167,rows,[180,139,137,112])
para(327,"Gain compares LangChain with the standard report pipeline using the same embedding. The standard dense comparison used exact search over 20,605 shared chunks. LangChain used its own two v2 indexes.")
text(36,390,"Manual evidence by document     /     Hit@5 count   |   MRR@5",13,teal,True)
rows=[["Embedding","HR dense","HR hybrid","MM dense","MM hybrid"]]
for name,m in zip(names,models):
    rows.append([name]+[pair(stats[c+" "+m][k]) for c in ["HR","MM"] for k in ["dense","hybrid"]])
table(406,rows,[104,116,116,116,116])
para(518,"HR covers 13 discipline and appeal questions. MM covers 12 materials management questions. All three hybrid variants missed the clause requiring the functional director to endorse an EPC proposal.")
text(36,585,"Standalone dense search across both manuals",13,teal,True)
rows=[["Embedding","Hit@1","Hit@3","Hit@5","MRR@5","Hit@10","MRR@10"]]
for name,m in zip(names,models):
    s=stats["Pages "+m]
    rows.append([name]+[f"{s[k]:.3f}" for k in ("hit1","hit3","hit5","mrr5","hit10","mrr10")])
table(601,rows,[112,76,76,76,76,76,76])
para(718,"This test ranks unique PDF pages from both manuals together. Each question has one verified page, so Recall@5 equals Hit@5. Retrieving the correct page can still miss the passage containing the answer. The rankings were stable across three passes.")
para(783,"The manual questions rephrase unused cases from the earlier 60-item reference bank. All 75 prompts differ from the earlier combined set. Different question difficulty limits comparisons between corpora and benchmark dates.")
pdf.showPage()
start("Generated answers for annual reports","The standard pipeline used Qwen3 8B to generate 75 answers. Each judgment checks the requested facts, units, scope and citations. The other eight paths were evaluated through answer context only.")
rows=[["Embedding","Supported","Abstained","Retrieval","End to end"]]
for name,m in zip(names,models):
    s=stats["Answers "+m]
    rows.append([name,f"{s['supported']}/23",f"{s['abstained']}/2",f"{s['retrieval']:.2f} s",f"{s['total']:.2f} s"])
table(152,rows,[131,105,106,110,116])
para(264,"Times are medians across all 25 prompts, including abstention checks. They include local model loading and some concurrent benchmark traffic. Treat the times as observations from this run.")
text(36,332,"Why plausible answers lost credit",14,teal,True)
notes=[
("Q04    Two defensible values","The FY 2021–22 overview reports 1,805 LKM and the detailed account gives 1,803.86 LKM. Both count. The 41,714.37 LKM figure describes a completed programme and does not answer the annual question."),
("Q05    Scholarships and recipients","The report describes 1,000 scholarships. All three answers instead gave the 891 students supported. The number of awards offered differs from the number of recipients."),
("Q11    Conflicting training costs","The question asks for human capital inputs on PDF page 34, which gives INR 5,054 million. Page 57 corroborates it. All three cited page 56, which gives a total training cost of INR 5,095 million."),
("Q12    Applications and grants","ONGC filed nine patents and received 31 grants. The responses used the grant count for a question about filings or omitted the number filed."),
("Q18    Currency units","The shareholder letter reports INR 929 crore. INR 9,290.82 million is roughly INR 929.08 crore. Reporting 9,290.82 crore overstates the amount by a factor of ten."),
("Q22–23    Two reports required","Both years need supporting passages. A correct calculation without the two source values does not qualify. For FY 2023–24 training, either the reported hours or the alternative manhours figure was accepted with evidence.")
]
for i,(title,body) in enumerate(notes):
    text(36,370+77*i,title,10.8,teal,True)
    para(378+77*i,body,size=9.6,maxheight=51)
pdf.showPage()

for corpus,title,paths in [
    ("Reports","Annual reports",[("Reports",m) for m in models]+[("LangChain",m) for m in models[1:]]),
    ("Research","Research papers",[("Research",m) for m in models]),
    ("Manuals","HR and materials management",[("Manuals",m) for m in models])]:
    index={(r["corpus"],r["model"],int(r["number"])):r for r in data}
    for part in range(2):
        start(title+f"   /   {part+1} of 2","Each triplet gives the first complete rank for dense, hybrid and answer context at five. A dash means missing evidence. N, Q and B denote Nomic, Qwen3 and BGE-M3. LC denotes LangChain.")
        y=148
        headers=["N","Q","B"]+(["LC Q","LC B"] if corpus=="Reports" else [])
        box(36,y,568,21,navy)
        text(42,y+14,"QUESTION   /   REFERENCE ANSWER",8,"#FFFFFF",True)
        left=604-47*len(paths)
        for j,h in enumerate(headers):
            text(left+47*j+10,y+14,h,8,"#FFFFFF",True)
        y+=21
        for n in range(1+13*part,min(14+13*part,26)):
            r=index[paths[0]+(n,)]
            if n%2:box(36,y,568,50,light)
            text(41,y+16,f"{n:02}",9,teal,True)
            end=para(y+4,r["question"],63,left-69,8.3,32)
            para(end+1,r["expected"] or "Abstain",63,left-69,8,21)
            for j,key in enumerate(paths):
                a=index[key+(n,)]
                triplet=" / ".join(a[s] if a[s]!="0" else "–" for s in ("dense","hybrid","context"))
                text(left+47*j+3,y+26,triplet if a["context"] else "n/a",8.2,teal if a["context"]!="0" else gray,True)
            y+=50
        pdf.showPage()
pdf.save()
