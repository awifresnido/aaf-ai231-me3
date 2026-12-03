"""Publish verified, original AI-221 report figures in the workspace website."""
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.request import ProxyHandler, Request, build_opener

ARTIFACT_URL = "http://192.168.5.11:8765"
PNG = b"\x89PNG\r\n\x1a\n"
MAX_IMAGE = 4 * 1024 * 1024
FIGURES = (
    ("Background &amp; Context", "report-05", 1, "Process flow schematic of the metallurgical acid plant"),
    ("Methodology", "report-32", 20, "Hybrid forecasting method for temperature prediction"),
    ("Results", "report-30", 19, "Per-horizon test RMSE for all models against the physics baseline"),
)


def atomic_write(path, data, mode):
    with NamedTemporaryFile(dir=path.parent, delete=False) as staging:
        temporary = Path(staging.name)
        try:
            staging.write(data)
            staging.flush()
            staging.close()
            temporary.chmod(mode)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def fetch_png(opener, reference, token, base_url):
    if not isinstance(reference, str) or not re.fullmatch(r"[a-f0-9]{64}\.png", reference):
        raise ValueError("Invalid report artifact reference.")
    request = Request(f"{base_url.rstrip('/')}/{reference}", headers={"Authorization": f"Bearer {token}"})
    with opener.open(request, timeout=8) as response:
        if response.headers.get_content_type() != "image/png":
            raise ValueError("The published artifact is not a PNG.")
        data = response.read(MAX_IMAGE + 1)
    if len(data) > MAX_IMAGE or not data.startswith(PNG) or sha256(data).hexdigest() != reference[:-4]:
        raise ValueError("The published PNG failed integrity verification.")
    return data


def embed_source_figures(workspace, pilot=None, base_url=ARTIFACT_URL):
    pilot = pilot or Path.home() / "me4-ai221-pilot.qn5sot"
    report = workspace / "report"
    index = report / "index.html"
    assets = report / "source-figures"
    if report.resolve() != report or index.resolve() != index or assets.resolve() != assets:
        raise ValueError("The report or its source figure directory is a symbolic link.")
    original = index.read_bytes()
    html = original.decode("utf-8")
    refs = json.loads((pilot / "enriched/artifacts.json").read_text(encoding="utf-8"))
    token = (pilot / "pilot-token").read_text(encoding="utf-8").strip()
    if not token:
        raise ValueError("The source image token is missing.")
    opener = build_opener(ProxyHandler({}))
    published = []
    for heading, page, number, description in FIGURES:
        anchor = f"<h2>{heading}</h2>"
        if html.count(anchor) != 1:
            raise ValueError(f"The report heading for figure {number} could not be found.")
        data = fetch_png(opener, refs[page], token, base_url)
        path = f"source-figures/{page}.png"
        caption = f"Figure {number}. {description}. Source: AI-221 report, page {int(page[-2:])} ({page})."
        markup = (
            f'<figure data-ai221-source="{page}" style="margin:16px 0 22px">'
            f'<a href="{path}"><img src="{path}" alt="{escape(description)} (original report page)" '
            'loading="lazy" style="display:block;width:min(100%,640px);height:auto;margin:auto"></a>'
            f'<figcaption style="margin-top:8px;color:#45546c;font-size:.85rem">{escape(caption)}</figcaption>'
            '</figure>'
        )
        existing = rf'<figure data-ai221-source="{page}".*?</figure>'
        if re.search(existing, html, re.DOTALL):
            html = re.sub(existing, lambda _: markup, html, flags=re.DOTALL)
        else:
            html = html.replace(anchor, f"{anchor}\n    {markup}", 1)
        published.append((path, data, caption))

    assets.mkdir(exist_ok=True)
    for path, data, _ in published:
        atomic_write(report / path, data, 0o644)
    if index.read_bytes() != original:
        raise ValueError("The report changed while the images were downloading. Try again.")
    if html.encode("utf-8") != original:
        atomic_write(index, html.encode("utf-8"), index.stat().st_mode & 0o777)
    return {
        "ok": True,
        "path": "report/index.html",
        "figures": [{"path": f"report/{path}", "source": caption} for path, _, caption in published],
        "spoken": "I added the original process flow, hybrid forecasting method, and model comparison figures with source citations.",
    }
