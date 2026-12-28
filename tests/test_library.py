from types import SimpleNamespace
from unittest.mock import Mock
from app.library import inventory, distinct


def test_shared_inventory(tmp_path):
    for name, body in [("manual.txt","hr"),("alias.txt","hr"),("note.txt","abc"),
                       ("a_doc.txt","same"),("b_doc.txt","different"),("c_copy.txt","same")]:
        (tmp_path/name).write_text(body)
    def point(key, name):
        return SimpleNamespace(payload=dict(document_id=key,filename=name))
    client=Mock()
    client.collection_exists.side_effect=lambda name: name=="ongc_manual_hr_index"
    client.scroll.side_effect=[
        ([point("orphan","lost.txt"),point("a","doc.txt")],1),
        ([point("b","doc.txt"),point("c","copy.txt")],None),
        ([point("hr","manual.txt"),point("hr","manual.txt")],None),
    ]
    records=[dict(document_id=i,filename=name,stored_name=i+"_"+name,status="ready",pages=1)
             for i,name in [("a","doc.txt"),("b","doc.txt"),("c","copy.txt")]]
    docs=inventory(tmp_path,records,client,"primary")
    unique=distinct(docs)
    assert len(unique)==4
    assert sorted(d["filename"] for d in unique)==["copy.txt","doc.txt","manual.txt","note.txt"]
    assert next(d for d in unique if d["document_id"]=="hr")["chunk_count"]==2
    assert next(d for d in unique if d["filename"]=="note.txt")["status"]=="Not indexed"
    assert all("_digest" not in d for d in unique)
    for d in docs:
        d["allowed"]=d["document_id"]=="a"
    assert [d["document_id"] for d in distinct(docs) if d["allowed"]]==["a"]
