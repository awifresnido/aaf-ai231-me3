import json, urllib.request
md_s = open("/home/aldwinrpi4/me4-voice-comparison-pages/schedule.md").read()
md_o = open("/home/aldwinrpi4/me4-voice-comparison-pages/operations.md").read()
payload = {"mode": "gold", "collection": "voice_model_comparison",
           "question": "Which ferry is the cheapest?",
           "context": [{"page_id": "schedule", "markdown": md_s},
                        {"page_id": "operations", "markdown": md_o}]}
req = urllib.request.Request("http://127.0.0.1:8012/answer", json.dumps(payload).encode(),
                             {"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=60) as r:
    for line in r:
        print(line.decode().strip()[:200])
