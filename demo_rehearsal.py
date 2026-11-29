"""Blind rehearsal fixture with distinct document and spreadsheet evidence."""
import io
import json
import time
import zipfile
from urllib.request import Request, urlopen

URL = "http://127.0.0.1:18114"


def call(path, data=None):
    with urlopen(Request(URL+path, data), timeout=120) as response:
        return json.load(response)


def main():
    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle,"w") as files:
        files.writestr("policy.md","# Spending limit\nEffective 2026-06-01, the quarterly single-project spending ceiling is PHP 92,500.")
        files.writestr("costs.csv","Project,Spending (PHP)\nOrchid,111750\nElm,81400")
        files.writestr("misc.bin",b"unrecognized")
    cid=call("/upload",bundle.getvalue())["collection"]
    question="Compare Orchid spending in costs.csv with the ceiling in policy.md. By how much is Orchid over the ceiling?"
    def ask(q, **extra):
        return call("/ask",json.dumps(dict(collection=cid,question=q,**extra)).encode())
    start=time.monotonic()
    while True:
        status=call("/status?collection="+cid)
        if status["state"]!="extracting":
            break
        if time.monotonic()-start>120:
            raise TimeoutError("Intake")
        time.sleep(.25)
    initial=ask(question)
    for _ in range(60):
        status=call("/status?collection="+cid)
        if status["state"]!="embedding":
            break
        time.sleep(1)
    result=ask(question)
    missing=ask("What is the cell phone number of the Orchid manager?")
    follow=ask("What is its spending limit?",history=[{"question":question,"answer":result["answer"]}])
    print(json.dumps(dict(status=status,initial=initial,answer=result,missing=missing,follow=follow),indent=2))
    assert "19250" in result["answer"].replace(",","")
    assert any("costs.csv" in key for key in result["cited"])
    assert any("policy.md" in key for key in result["cited"])
    assert any(row["state"]=="unsupported" for row in status["files"])


if __name__=="__main__":
    main()
