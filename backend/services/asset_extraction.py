"""按资产编号及字段提取生图提示词，保留来源行号。"""

import re
from collections import Counter

SECTIONS = {"场景": "scene", "道具": "prop", "角色": "character", "人物": "character"}
PREFIX = {"SC": "scene", "PR": "prop", "CH": "character"}
FIELDS = {
    "scene": ("场景生成提示词", "正面构图提示"),
    "prop": ("道具生成提示词",),
    "character": ("完整生图提示词",),
}
HEADING = re.compile(r"^(#{1,6})\s+(.+)$")
TITLE = re.compile(r"((SC|PR|CH)-\d+)(-V\d+)?[\s｜|]+(.+)")
FIELD = re.compile(r"^[-*+]\s*([^：:]+)[：:]\s*(.*)$")


def read_fields(lines, start, end, required):
    fields = {}
    active = None
    for i in range(start, end):
        line = lines[i].strip()
        match = FIELD.match(line)
        if match:
            key, value = match.groups()
            key = re.sub(r"[（(]全部视角共用[）)]$", "", key.strip())
            active = key if key in required else None
            if active:
                if key in fields:
                    raise ValueError(f"第 {i + 1} 行重复字段 {key}")
                fields[key] = (i + 1, [value])
        elif active and line:
            fields[active][1].append(line)

    parts, numbers = [], []
    for key in required:
        if key not in fields:
            raise ValueError(f"缺少 {key}")
        number, values = fields[key]
        value = "\n".join(values).strip()
        if not value:
            raise ValueError(f"第 {number} 行 {key} 为空")
        parts.append(value)
        numbers.append(number)
    return "\n".join(parts), numbers


def extract(text: str):
    lines = text.splitlines()
    headings = [(i, len(m[1]), m[2].strip()) for i, line in enumerate(lines)
                if (m := HEADING.match(line.strip()))]
    assets, errors = [], []
    seen = set()
    characters, variants = {}, set()
    section = parent = None
    for index, (i, level, title) in enumerate(headings):
        if level <= 2:
            label = re.sub(r"^[一二三四五六七八九十\d]+[、.．\s]*", "", title)
            section = SECTIONS.get(label) if level == 2 else None
            parent = None
            continue
        if not section:
            continue
        match = TITLE.fullmatch(title)
        if not match or PREFIX[match[2]] != section:
            errors.append(f"第 {i + 1} 行无法识别资产标题 {title}")
            continue
        base, prefix, suffix, description = match.groups()
        code = base + (suffix or "")
        if code in seen:
            errors.append(f"第 {i + 1} 行编号重复 {code}")
            continue
        seen.add(code)
        name, _, variant = description.replace("|", "｜").partition("｜")
        if prefix == "CH":
            if not suffix:
                parent = base
                characters[base] = name.strip()
                continue
            if parent != base or characters[base] != name.strip():
                errors.append(f"第 {i + 1} 行 {code} 与上级角色不符")
                continue
            variants.add(base)
        end = headings[index + 1][0] if index + 1 < len(headings) else len(lines)
        try:
            prompt, numbers = read_fields(lines, i + 1, end, FIELDS[section])
        except ValueError as exc:
            errors.append(f"第 {i + 1} 行 {code}：{exc}")
            continue
        assets.append({
            "type": section, "code": code, "name": name.strip(),
            "variant": variant.strip() or None, "prompt": prompt,
            "prompt_lines": numbers,
        })

    for code in characters.keys() - variants:
        errors.append(f"{code} 没有对应角色状态")
    if not assets:
        errors.append("未提取到任何资产，请检查二级标题和资产编号")
    if errors:
        raise ValueError("\n".join(errors))
    counts = Counter(item["type"] for item in assets)
    return {"counts": {kind: counts[kind] for kind in FIELDS}, "character_count": len(characters), "assets": assets}
