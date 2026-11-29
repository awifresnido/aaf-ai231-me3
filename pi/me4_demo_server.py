"""Local browser intake and existing ME4-compatible document endpoints."""
import json
import os
import re
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

import me4_bundle as bundle
from me4_adapter import Handler as PilotHandler

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>ME4 document QA</title><style>body{font:16px/1.5 system-ui;max-width:54rem;margin:3rem auto;padding:0 1rem;color:#182833}section{margin:1.5rem 0}button,input,textarea{font:inherit}textarea{width:100%;min-height:4rem}pre,output{white-space:pre-wrap;overflow-wrap:anywhere}button{padding:.35rem .8rem}small{color:#465965}</style>
<h1>ME4 document QA</h1><section><label>Document ZIP <input id="file" type="file" accept=".zip"></label> <label><input id="offline" type="checkbox" checked> Offline collection (local excerpts only)</label> <button id="upload">Index ZIP</button>
<p id="state"></p><small id="collection"></small><details><summary>File inventory</summary><pre id="inventory"></pre></details></section>
<section><label for="q">Question</label><textarea id="q"></textarea><label><input id="web" type="checkbox"> Include web sources</label> <button id="ask">Ask</button></section>
<output id="answer"></output><pre id="sources"></pre>
<script>
const el=id=>document.getElementById(id);let collection=localStorage.me4Collection||'',history=[],timer;
async function request(url,options){const r=await fetch(url,options),v=await r.json();if(!r.ok)throw Error(v.error||r.status);return v}
async function refresh(){if(!collection)return;el('collection').textContent='Collection '+collection;try{let s=await request('/status?collection='+collection);el('state').textContent=s.state+' · '+s.records+' records · '+s.embedded+' embedded';el('inventory').textContent=s.files.map(f=>f.name+' — '+f.state+' '+f.detail).join('\n');if(['extracting','embedding'].includes(s.state))timer=setTimeout(refresh,1500)}catch(e){el('state').textContent=e.message}}
el('upload').onclick=async()=>{try{const f=el('file').files[0];if(!f)return;clearTimeout(timer);const r=await request('/upload?offline='+(el('offline').checked?'1':'0'),{method:'POST',body:f});collection=localStorage.me4Collection=r.collection;history=[];el('answer').textContent='';el('sources').textContent='';refresh()}catch(e){el('state').textContent=e.message}};
el('ask').onclick=async()=>{const question=el('q').value.trim();if(!question||!collection)return;el('ask').disabled=true;el('answer').textContent='Searching…';try{let r=await request('/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({collection,question,history,web:el('web').checked})});el('answer').textContent=r.answer;el('sources').textContent=[r.route,...r.cited].filter(Boolean).join('\n');history.push({question,answer:r.answer})}catch(e){el('answer').textContent=e.message}finally{el('ask').disabled=false}};refresh();
</script></html>""".replace("join('\n')","join('\\n')")


class Handler(PilotHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/":
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif url.path == "/status":
            try:
                self._json(bundle.status(parse_qs(url.query)["collection"][0]))
            except (ValueError,KeyError) as exc:
                self._json({"error":str(exc)},400)
        else:
            super().do_GET()

    def do_POST(self):
        try:
            origin = self.headers.get("Origin")
            if origin and urlsplit(origin).netloc != self.headers.get("Host"):
                self._json({"error":"Cross-origin request denied"},403)
                return
            if urlsplit(self.path).path == "/upload":
                length = int(self.headers.get("Content-Length",0))
                if not 0 < length <= 128*1024*1024:
                    raise ValueError("ZIP size must be between 1 byte and 128 MiB")
                self._json({"collection":bundle.create(self.rfile.read(length),parse_qs(urlsplit(self.path).query).get('offline')==['1'])},202)
                return
            if self.path not in ("/ask","/answer","/retrieve"):
                return super().do_POST()
            req = self._body()
            collection = req.get("collection","")
            if self.path == "/ask" or (re.fullmatch("[a-f0-9]{32}",collection)
                                       and req.get("mode","e2e") == "e2e"):
                if self.path == "/retrieve":
                    rows,route = bundle.retrieve(collection,req["question"])
                    self._json({"pages":[row["id"] for row in rows[:int(req.get("k",10))]],"route":route})
                else:
                    result = bundle.answer(collection,req["question"],req.get("history"),req.get("web",False))
                    if self.path == "/answer":
                        body = ("data: "+json.dumps({"delta":result["answer"]})+"\n\n"+
                                "data: "+json.dumps({"done":True,"cited":result["cited"]})+"\n\n").encode()
                        self.send_response(200)
                        self.send_header("Content-Type","text/event-stream")
                        self.send_header("Content-Length",str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                    else:
                        self._json(result)
                return
            if self.path == "/answer":
                return self._stream_answer(req)
            from me4_adapter import retrieve
            self._json({"pages":retrieve(collection,req["question"],int(req.get("k",10)))})
        except Exception as exc:
            self._json({"error":str(exc)[:250]},400 if isinstance(exc,(ValueError,KeyError)) else 502)


if __name__ == "__main__":
    bundle.resume()
    ThreadingHTTPServer(("127.0.0.1",int(os.getenv("ME4_DEMO_PORT",8014))),Handler).serve_forever()
