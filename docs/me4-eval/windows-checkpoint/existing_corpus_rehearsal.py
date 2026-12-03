"""Exercise shared document memory against already indexed ME4 corpora."""
import argparse
import json
import re
import time
from urllib.request import Request, urlopen
from uuid import uuid4


def rehearse(base, restart=None, *, mixed=False, web=False):
    session = "rehearsal-" + uuid4().hex
    events = []

    def call(path, **data):
        start = time.monotonic()
        request = Request(base + path, json.dumps(data).encode(),
                          {"Content-Type": "application/json"})
        with urlopen(request, timeout=120) as response:
            result = json.load(response)
        events.append({"path": path, "seconds": round(time.monotonic() - start, 3),
                       "route": result.get("route"), "sources": result.get("sources", [])})
        return result

    corpus = "ai221-enriched"
    voice = "/jobs/voice/corpus"
    call(voice, client=session, selection=corpus)
    result = call("/ask", session=session, collection=corpus,
                  question="What is the forecasting task described in the acid-plant report?")
    assert result["turn_id"] and result["cited"], result
    assert re.search(r"forecast|predict", result["answer"], re.I), result
    if restart:
        restart()
    followup = "Which page was that from?"
    recalled = call(voice, client=session, question=followup)
    assert recalled["route"] == "citation-followup", recalled
    assert recalled["sources"] == result["cited"], recalled
    isolated = call(voice, client=session + "-other", corpus=corpus, question=followup)
    assert isolated["route"] != "citation-followup", isolated
    call(voice, client=session, selection=None)
    call(voice, client=session, selection=corpus)
    reset = call(voice, client=session, question=followup)
    assert reset["route"] != "citation-followup", reset
    if mixed:
        combined = call(voice, client=session, corpora=[corpus, "ai222"],
                        question="Compare the acid plant forecasting task with variational autoencoder "
                                 "reparameterization in the VAE slides. Cite each collection.")
        assert any("acid-plant report" in source for source in combined["sources"]), combined
        assert any("VAE.pdf" in source for source in combined["sources"]), combined
    if web:
        combined = call("/ask", session=session, collection=corpus, web=True,
                        question="What does the acid-plant report forecast, and according to the official "
                                 "BIPM SI Brochure, what is the SI unit of thermodynamic temperature?")
        assert any("acid-plant report" in source for source in combined["cited"]), combined
        assert any(re.match(r"https?://(?:www\.)?bipm\.org/", source)
                   for source in combined["cited"]), combined
        assert "kelvin" in combined["answer"].lower(), combined
    return events


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="URL of an isolated ME4 instance with the AI221 pilot corpus")
    parser.add_argument("--mixed", action="store_true", help="Also check evidence from AI221 and AI222")
    parser.add_argument("--web", action="store_true", help="Also exercise the instance's public web provider")
    args = parser.parse_args()
    print(json.dumps(rehearse(args.url.rstrip("/"), mixed=args.mixed, web=args.web), indent=2))
