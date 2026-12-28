"""Run with the corresponding pipeline checkout as the second argument."""
import json, os, sys, time
from pathlib import Path
from fresh25 import CASES

mode, root = sys.argv[1:3]
root = Path(root).resolve()
sys.path.insert(0,str(root))
os.environ.update(QDRANT_URL="http://127.0.0.1:6333",OLLAMA_URL="http://127.0.0.1:11434")
out = Path("output/fresh25-"+mode+".json")
rows = json.loads(out.read_text(encoding="utf8")) if out.exists() else []
done = {(r["model"],r.get("number")) for r in rows}
models = {"nomic":"nomic-embed-text","qwen3":"qwen3-embedding:0.6b","bge-m3":"bge-m3"}

def run(model,cases,fetch):
    for n,(category,q,expected,ref) in enumerate(cases,1):
        if (model,n) in done:
            continue
        start = time.perf_counter()
        dense,hybrid,context = fetch(q,ref)
        rows.append(dict(model=model,number=n,question=q,category=category,expected=expected,
                         reference=ref,dense=dense,hybrid=hybrid,context=context,
                         seconds=time.perf_counter()-start))
        tmp = out.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows,ensure_ascii=False,default=str),encoding="utf8")
        tmp.replace(out)
        print(model,n,flush=True)

if mode == "langchain":
    from generation.langchain_rag_pipeline import LangChainAnswerRetriever
    from retrieval.langchain.Lretriever import _LangChainRanking, LangChainVectorStore
    for model in ["qwen3","bge-m3"]:
        store = LangChainVectorStore(read_only=True,model=models[model])
        ranker = _LangChainRanking(store)
        answer = LangChainAnswerRetriever(store)
        def fetch(q,ref):
            return store.search(q,top_k=5),ranker.retrieve(q,top_k=5),answer.retrieve(q,top_k=8)
        run(model,CASES,fetch)

if mode == "research":
    from functools import lru_cache
    from retrieval.research.pipeline import ResearchPipeline
    os.environ["RESEARCH_PDF_DIR"] = str(root.parent / "research-pdfs")
    cases = [
        ("MHD","When was the heat source/sink paper accepted for publication?","August 3, 2026",1),
        ("MHD","What order and homogeneity of chemical reaction does the porous flow model assume?","first-order homogeneous",1),
        ("MHD","Which physical force explains the velocity reduction under a magnetic field?","Lorentz force",1),
        ("MHD","What numerical approximation was used for inverse Laplace transforms?","Riemann-sum approximation",[1,7]),
        ("MHD","What happens to fluid velocity when the medium becomes less permeable?","decreases",[1,10]),
        ("MHD","Which reaction type produces higher solutal concentration, exothermic or endothermic?","exothermic",[9,11]),
        ("MHD","What two Schmidt numbers distinguish heavier and lighter species in the Figure 2 discussion?","7.0 and 0.75",9),
        ("MHD","How does the RSA versus PDEPE error change as cylinder radius rises?","0.5% to 0.1%",9),
        ("MHD","At what limiting time does the conclusion identify thermal instability?","t approaches 1",11),
        ("MHD","Who is credited with data curation in the heat source paper?","Y.J.D.",11),
        ("MHD","How does higher magnetic field intensity affect skin friction in the tube?","reduces it",[1,11]),
        ("MHD","What three dependent variables were covered by the dimensionless governing equations?","velocity, temperature and concentration",1),
        ("Clay","Which oil field is named in the Oboboru nanoclay study title?","Apara",1),
        ("Clay","Which university is listed for the petroleum engineering authors?","Rivers State University",1),
        ("Clay","At what collected volume was timing stopped during viscosity measurement?","50 ml",4),
        ("Clay","Which oxide was most abundant and which was least abundant in the clay?","silicon oxide and iron oxide",6),
        ("Clay","What were the W1 and W2 masses for Oboboru clay in Table 1?","68.15 and 94.68 g",6),
        ("Clay","What initial crude oil density was reported in g/cm3?","0.8675",7),
        ("Clay","What were the initial kinematic and dynamic viscosity values in Table 2?","14.404 cSt and 12.496 cP",7),
        ("Clay","What flash point was recorded for the initial crude oil sample?","58 C",7),
        ("Clay","How does API gravity relate to oil density according to the Figure 3 discussion?","inverse relationship",8),
        ("Clay","What initial API gravity does the nanoclay paper give in its Figure 6 discussion?","31.6124",10),
        ("Clay","Which journal volume and issue published the Apara field study?","10, issue 2",1),
        ("Clay","Which two oxides follow silicon oxide in descending abundance in Oboboru clay?","aluminum oxide and magnesium oxide",6),
        ("Both","Give the first author of the MHD paper and the oil field in the clay paper title.","Pratikshya Dash and Apara",[1,1]),
    ]
    for model,name in models.items():
        os.environ["RESEARCH_EMBEDDING_MODEL"] = name
        pipe = ResearchPipeline()
        embed = pipe._embed
        cached = lru_cache(None)(lambda texts: embed(list(texts)))
        pipe._embed = lambda texts: cached(tuple(texts))
        chunks = pipe._chunks()
        pipe._chunks = lambda: chunks
        def fetch(q,ref):
            dense = pipe.retrieve(q,mode="dense")
            hybrid = pipe.retrieve(q,mode="hybrid")
            return dense,hybrid,hybrid
        run(model,cases,fetch)

if mode in ("manuals","pages"):
    import hashlib, uuid, requests
    import numpy as np
    from retrieval import vector_store as vs
    from retrieval.retriever import Retriever
    base = root / "local_testing/benchmark"
    def load(p):
        return json.loads(p.read_text(encoding="utf8"))
    labels = {x["test_id"]:x for x in load(base/"ground_truth.json")}
    questions = {
        "MM002":"Where should I send the approved forecast with its technical drawings and specifications?",
        "MM003":"Prices are falling sharply in the market. Can we sign a rate contract for these items?",
        "MM005":"Under 8.7.1, what is the ceiling for one purchase without hand quotations or formal enquiries?",
        "MM006":"Which director must endorse a proposed EPC contract?",
        "MM007":"How are bids for unified Single Facility Management Services to be evaluated?",
        "MM008":"How far can we revise tender quantities up or down before opening price bids?",
        "MM011":"Which automatic valuation codes apply to a foreign supplier's purchase order in ICB?",
        "MM012":"Can stamp paper be purchased after the bank guarantee is executed?",
        "MM013":"Whose expert views are sought for an unavoidable exception to the Integrity Pact?",
        "MM016":"For extra items, as of what date should prevailing market rates be determined?",
        "MM017":"Who must clear essential independent third-party inspection before tendering a project worth less than one crore?",
        "MM018":"Which officers can certify an LSTK contractor's work for progress payments?",
        "CDA012":"At what combined value must I report gifts received from the same donor over twelve months?",
        "CDA013":"Which unpaid or occasional activities are permitted without prior sanction if my official duties are unaffected?",
        "CDA014":"With whom are ordinary business dealings exempt from the lending and borrowing restriction?",
        "CDA016":"Must a capitation fee for my child's admission be disclosed, and under what classification?",
        "CDA017":"When is the yearly full return of both movable and immovable assets due?",
        "CDA018":"Whom should a staff member notify immediately following arrest or conviction?",
        "CDA019":"What notification is required when an employee marries a foreign national?",
        "CDA020":"Whose clearance do I need to apply to study at an overseas university?",
        "CDA021":"Where is an employee normally headquartered during suspension?",
        "CDA024":"After receiving charges and imputations, how soon must I normally appear before the Inquiring Authority?",
        "CDA026":"What is the time limit for seeking review of a premature retirement order?",
        "CDA027":"How many days do I usually have to appeal after receiving the order?",
        "CDA029":"What new evidence would justify reopening a case by the Board under Rule 55?",
    }
    cases = [(key,q,labels[key]["expected_answer"],[labels[key]["document"],labels[key]["relevant_pages"]]) for key,q in questions.items()]
    chunks = load(next((base/"cache").glob("corpus-*.json")))["chunks"]
    docs = {c["filename"]:c["document_id"] for c in chunks}
    for f,meta in load(base/"results/run_metadata.json")["run"]["labels"]["documents"].items():
        assert hashlib.sha256((Path("data/uploads")/f).read_bytes()).hexdigest()==meta["sha256"]
    class Adapter:
        def embed_query(self,q):
            return vector(cfg["query_prefix"]+q)
    def vector(text):
        response=requests.post("http://127.0.0.1:11434/api/embed",json={"model":cfg["id"],"input":text},timeout=600)
        response.raise_for_status()
        return response.json()["embeddings"][0]
    for cfg in load(base/"benchmark_config.json")["models"]:
        model = next(k for k,v in models.items() if cfg["id"].split(":latest")[0]==v)
        sample = vector(cfg["document_prefix"]+chunks[0]["text"])
        dirs = []
        for folder in (base/"cache").glob("embed-*"):
            first = np.load(folder/"batch-0000000.npz")["vectors"][0]
            if len(first)==len(sample) and np.dot(first,sample)>.999:
                dirs.append(folder)
        assert len(dirs)==1,dirs
        vectors=np.vstack([np.load(p)["vectors"] for p in sorted(dirs[0].glob("batch-*.npz"))])
        assert len(vectors)==len(chunks)
        for i in [len(chunks)//2,-1]:
            assert np.dot(vectors[i],vector(cfg["document_prefix"]+chunks[i]["text"]))>.999
        print(model,"verified",len(chunks),flush=True)
        if mode == "pages":
            sys.path.insert(0,str(base))
            from retrieval_benchmark import evaluate
            page_questions = [dict(labels[key],question=q) for key,q in questions.items()]
            results=evaluate(lambda q:np.asarray(Adapter().embed_query(q),dtype=np.float32),
                             vectors,dict(chunks=chunks),page_questions,10,3)
            assert all(not r["error"] for r in results)
            rows=[r for r in rows if r["model"]!=model]+[dict(r,model=model) for r in results]
            out.write_text(json.dumps(rows,indent=2),encoding="utf8")
            continue
        vs.COLLECTION_NAME="fresh25_"+uuid.uuid4().hex
        vs.VECTOR_SIZE=len(sample)
        retriever=Retriever()
        retriever.embedder=Adapter()
        store=retriever.vector_store
        try:
            store.ensure_payload_indexes()
            for f,doc in docs.items():
                idx=[i for i,c in enumerate(chunks) if c["filename"]==f]
                store.add_chunks([chunks[i] for i in idx],vectors[idx].tolist(),doc,f)
            assert store.client.count(vs.COLLECTION_NAME,exact=True).count==len(chunks)
            def fetch(q,ref):
                ids=[docs[ref[0]]]
                d=retriever.retrieve(q,document_ids=ids,mode="dense")
                h=retriever.retrieve(q,document_ids=ids,mode="hybrid")
                return d,h,h[:5]
            run(model,cases,fetch)
        finally:
            store.client.delete_collection(vs.COLLECTION_NAME)
