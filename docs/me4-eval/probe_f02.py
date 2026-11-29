import json, urllib.request
# e2e same question: what evidence does the adapter actually send?
req = urllib.request.Request("http://127.0.0.1:8012/retrieve", json.dumps({
    "collection": "voice_model_comparison", "question": "Which ferry is the cheapest?", "k": 5}).encode(),
    {"Content-Type": "application/json"})
print("retrieve:", urllib.request.urlopen(req, timeout=10).read().decode())
