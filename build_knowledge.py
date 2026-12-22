"""Explicit online import and incremental offline indexing for Abletonius."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urljoin

BASE = Path(__file__).resolve().parent
DATA = BASE / ".knowledge"
MANUAL = "https://www.ableton.com/en/live-manual/12/"
INTRO = "https://help.ableton.com/hc/en-us/articles/206407024-Live-Intro-Features"
LOM = "https://docs.cycling74.com/apiref/lom/"
MODEL = "BAAI/bge-small-en-v1.5"
GROUPS = ("ableton", "capabilities", "integration", "theory", "production", "plugins", "preferences")


def fetch(url, refresh=False, *, offline=False):
    from bs4 import BeautifulSoup
    path = DATA / "cache" / (hashlib.sha256(url.encode()).hexdigest() + ".html")
    if offline and not path.exists():
        raise FileNotFoundError("Run build_knowledge.py --download first")
    if not path.exists() or refresh:
        import httpx
        response = httpx.get(url, follow_redirects=True, timeout=45)
        response.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(response.content)
    return BeautifulSoup(path.read_text("utf8"), "html.parser")


def download(refresh=False):
    from huggingface_hub import hf_hub_download
    for file in ("tokenizer.json", "onnx/model.onnx"):
        hf_hub_download(MODEL, file, local_dir=DATA / "model")
    home = fetch(MANUAL + "welcome-to-live/", refresh)
    chapters = sorted({urljoin(MANUAL, a["href"].split("#")[0]) for a in
                       home.select('a[href^="/en/live-manual/12/"]')})
    if len(chapters) < 35:
        raise ValueError("Missing Live 12 chapter links")
    for i, url in enumerate(chapters, 1):
        print(i, url, flush=True)
        if not fetch(url, refresh).select_one("#chapter_content"):
            raise ValueError("Missing chapter " + url)
    for slug in ("", "song/", "track/", "clip/", "clipslot/", "device/", "deviceparameter/"):
        fetch(LOM + slug, refresh)
    (DATA / "chapters.json").write_text(json.dumps(chapters), "utf8")


def chunks(lines, limit=870):
    text = ""
    for line in lines:
        for word in line.split():
            if text and len(text) + len(word) > limit:
                yield text
                text = ""
            text = (text + " " + word).strip()
    if text:
        yield text


def sections(article):
    headings, lines, anchor = {}, [], ""
    for t in article.select("h1,h2,h3,h4,h5,p,li,tr,pre"):
        if t.find_parent(["li", "tr", "pre"]):
            continue
        text = t.get_text(" ", strip=True)
        if t.name.startswith("h"):
            if lines:
                yield " / ".join(headings.values()), anchor, lines
            level = int(t.name[1])
            headings = {k: v for k, v in headings.items() if k < level}
            headings[level] = text
            anchor = t.get("id", anchor)
            lines = []
        elif t.name == "tr":
            cells = [c.get_text(" ", strip=True) for c in t.select("th,td")]
            if len(cells) == 3 and "Windows" in t.find_parent("table").get_text():
                lines.append(f"{cells[0]} Windows {cells[1]} Mac {cells[2]}.")
            else:
                lines.append(" | ".join(cells))
        elif text:
            lines.append(text)
    if lines:
        yield " / ".join(headings.values()), anchor, lines


def passages(group, version, edition, title, source, lines):
    for text in chunks(lines):
        yield dict(group=group, version=version, edition=edition, title=title,
                   source=source, text=text)


def documents():
    chapters = json.loads((DATA / "chapters.json").read_text("utf8"))
    for url in chapters + [LOM + s for s in ("", "song/", "track/", "clip/", "clipslot/", "device/", "deviceparameter/")]:
        manual = url.startswith(MANUAL)
        if not manual and not url.startswith(LOM):
            raise ValueError("Unknown documentation source")
        page = fetch(url, offline=True)
        article = page.select_one("#chapter_content" if manual else "article")
        for title, anchor, lines in sections(article):
            yield from passages("ableton" if manual else "integration",
                "Live 12" if manual else "Cycling '74 LOM (online)", "all editions, check availability",
                title, url + "#" + anchor, lines)
    yield from passages("capabilities", "Live 12", "Intro", "Live Intro track and scene limits",
                        INTRO, ["Live 12 Intro supports a total of 16 audio and MIDI tracks combined and 16 scenes. Both Session View and Arrangement View are available."])
    for root in (BASE / "knowledge", DATA / "sources"):
        for group in GROUPS:
            folder = root / group
            if root.parent == DATA:
                folder.mkdir(exist_ok=True, parents=True)
            for path in sorted(folder.rglob("*")):
                if path.suffix.lower() not in (".pdf", ".md", ".txt") or not path.is_file():
                    continue
                if path.suffix.lower() == ".pdf":
                    from pypdf import PdfReader
                    for i, page in enumerate(PdfReader(path).pages, 1):
                        yield from passages(group, "local", "unspecified", path.stem + f" p. {i}",
                                            path.as_uri()+f"#page={i}", [page.extract_text() or ""])
                else:
                    for section in re.split(r"(?m)^#+ ", path.read_text("utf-8-sig")):
                        title, _, text = section.strip().partition("\n")
                        if title:
                            yield from passages(group, "local", "unspecified", title if text else path.stem,
                                                path.as_uri(), [text or title])


def build():
    import numpy as np
    from knowledge import Encoder
    records = list(documents())
    if len(records) < 100:
        raise ValueError("No usable documentation")
    encoder = Encoder()
    vectors = DATA / "vectors"
    vectors.mkdir(exist_ok=True)
    def key(r):
        return vectors / (hashlib.sha256((MODEL+r["title"]+" "+r["text"]).encode()).hexdigest()+".npy")
    todo = sorted((r for r in records if not key(r).exists()), key=lambda r: len(r["text"]))
    print(f"{len(records)} passages, {len(todo)} to embed", flush=True)
    for i in range(0, len(todo), 12):
        batch = todo[i:i+12]
        for r, v in zip(batch, encoder.encode([r["title"]+" "+r["text"] for r in batch])):
            np.save(key(r), v)
        if i % 240 == 0:
            print(i, flush=True)
    temp = DATA / "index.tmp.npz"
    np.savez(temp, records=json.dumps(records, ensure_ascii=False),
             vectors=np.stack([np.load(key(r), allow_pickle=False) for r in records]))
    temp.replace(DATA / "index.npz")
    print("Index ready", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Download missing public sources and BGE weights")
    parser.add_argument("--refresh", action="store_true", help="Fetch fresh public documents")
    args = parser.parse_args()
    if args.download or args.refresh:
        download(args.refresh)
    build()
