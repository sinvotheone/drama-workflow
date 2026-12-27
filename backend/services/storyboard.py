import re
import unicodedata
from difflib import SequenceMatcher

HEADING = re.compile(r"^##[ \t]+(区块\s*\d+)([^\n]*)", re.M)
SHOT = re.compile(r"^\s*【镜头\s*(\d+)[^】]*】")
FIELD = re.compile(r"^(人物|场景|群演)\s*[:：]\s*(.+)")
TIMES = {"白天": "日", "日间": "日", "夜晚": "夜", "夜间": "夜", "晚上": "夜",
         "日": "日", "夜": "夜", "傍晚": "傍晚", "黄昏": "黄昏", "旧时夜": "旧时夜",
         "清晨": "清晨", "凌晨": "凌晨", "深夜": "深夜", "晨": "清晨"}


def normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def scene_parts(text):
    parts = re.split(r"[·•｜|]", normalize(text))
    location = parts[0]
    period = re.search(r"\(([^()]+)\)$", location)
    if period and period[1] in TIMES:
        return location[:period.start()], TIMES[period[1]]
    return location, next((TIMES[p] for p in parts[1:] if p in TIMES), None)


def references(content):
    refs = {}
    shot = None
    for line in content.splitlines():
        line = line.strip()
        if marker := SHOT.match(line):
            shot = marker[1]
        field = FIELD.match(line)
        if not field:
            continue
        if field[1] == "场景":
            label = re.split(r"[。；;，,！!]", field[2], 1)[0].strip()
            if label:
                shots = refs.setdefault(("scene", label), [])
                if shot and shot not in shots:
                    shots.append(shot)
        else:
            extra = field[1] == "群演"
            for part in re.split(r"[，,、;；]", field[2]):
                part = part.strip()
                if re.match(r"^群演\s*[:：]", part):
                    extra = True
                    part = re.sub(r"^群演\s*[:：]\s*", "", part)
                if part and part not in ("无", "无人"):
                    refs.setdefault(("extra" if extra else "character", part), [])
    return refs


def match(kind, label, assets):
    if kind == "extra":
        return [], []
    key, period = scene_parts(label) if kind == "scene" else (normalize(label), None)
    exact, related, similar = [], [], []
    for item in assets:
        if item["type"] != kind:
            continue
        name, time = scene_parts(item["name"]) if kind == "scene" else (normalize(item["name"]), None)
        if name == key:
            related.append(item["id"])
            if period == time and "仅声音" not in (item["variant"] or ""):
                exact.append(item["id"])
        elif (score := SequenceMatcher(None, name, key).ratio()) >= 0.6:
            similar.append((score, item["id"]))
    if kind == "character" and not related:
        tagged = [a["id"] for a in assets if a["type"] == kind and a["variant"]
                  and key == normalize(f"{a['name']}（{a['variant']}）")
                  and "仅声音" not in a["variant"]]
        if tagged:
            return tagged if len(tagged) == 1 else [], tagged
    if kind == "scene" and period == "日" and not exact:
        exact = [a["id"] for a in assets if a["id"] in related and normalize(a["name"]) == key]
    unique = len(exact) == 1 and (period is not None or len(related) == 1)
    return exact if unique else [], related or [i for _, i in sorted(similar, reverse=True)[:4]]


def sections(text):
    text = text.lstrip("\ufeff")
    headings = list(HEADING.finditer(text))
    for pos, heading in enumerate(headings):
        end = headings[pos + 1].start() if pos + 1 < len(headings) else len(text)
        content = text[heading.end():end].strip()
        yield pos, heading, content


def parse(text, assets, choices, prompts=None):
    # New manual variants must not invalidate existing automatic bindings.
    assets = [a for a in assets if not a.get("code", "").startswith("MAN-")]
    custom = {}
    for (pos, kind, label), ids in choices.items():
        if kind == "custom":
            custom.setdefault(pos, []).append(dict(kind=kind, label=label, ids=ids, shots=[],
                                                   auto=[], candidates=[], manual=True))
    blocks, cache = [], {}
    for pos, heading, content in sections(text):
        original = content
        content = (prompts or {}).get(pos, original)
        refs = []
        for (kind, label), shots in references(content).items():
            if (kind, label) not in cache:
                cache[kind, label] = match(kind, label, assets)
            auto, candidates = cache[kind, label]
            manual = choices.get((pos, kind, label))
            refs.append(dict(kind=kind, label=label, shots=shots, candidates=candidates,
                             auto=auto, ids=auto if manual is None else manual, manual=manual is not None))
        refs.extend(custom.get(pos, []))
        blocks.append(dict(original=original if content != original else None, position=pos, title=heading[1], detail=heading[2].strip(), content=content,
                           shots=sum(bool(SHOT.match(line)) for line in content.splitlines()), refs=refs))
    return blocks
