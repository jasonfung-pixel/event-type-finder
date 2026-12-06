#!/usr/bin/env python3
"""Parse governance taxonomy markdown files into a structured JSON catalog."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

_BASE_DIR = Path(__file__).resolve().parent
DEFAULT_SKILL_MD = Path(os.environ.get("SKILL_MD_PATH", _BASE_DIR / "SKILL.md"))
DEFAULT_FACILITY_MD = Path(os.environ.get("FACILITY_MD_PATH", _BASE_DIR / "市容设施分类.md"))
DEFAULT_OUT = _BASE_DIR / "catalog.json"

SECTOR_RE = re.compile(r"^##\s+[一二三四]、(.+?)（(\d+-\d+)）$")
L1_RE = re.compile(r"^###\s+(\d+)\s+(.+?)(?:（.+）)?$")
SUBCAT_RE = re.compile(r"^####\s+(.+?)(?:（.+）)?$")


def _clean_cell(text: str) -> str:
    """Normalize markdown table cell values."""
    cleaned = text.strip().replace("**", "")
    return "" if cleaned == "/" else cleaned


def _parse_facility_supplement(path: Path) -> tuple[dict[str, dict], str]:
    """Extract extra tags, event subtypes, and search keywords from facility supplement doc."""
    text = path.read_text(encoding="utf-8")
    facility_map: dict[str, dict] = {}
    distinction_note = ""

    for line in text.splitlines():
        s = line.strip()
        if s.startswith("景观灯与路灯区别："):
            distinction_note = s
        if not s.startswith("|") or s.startswith("|---"):
            continue
        cols = [c.strip().replace("**", "") for c in s.strip("|").split("|")]
        if len(cols) == 3 and cols[0] != "设施类型":
            ftype, tags, subtypes = cols
            entry = facility_map.setdefault(ftype, {"tags": [], "subtypes": [], "keywords": []})
            entry["tags"].extend(t.strip() for t in tags.split("、") if t.strip())
            if not subtypes.startswith("（归入"):
                entry["subtypes"].extend(t.strip() for t in subtypes.split("、") if t.strip())
        elif len(cols) == 2 and cols[0] != "设施类型":
            ftype, kws = cols
            entry = facility_map.setdefault(ftype, {"tags": [], "subtypes": [], "keywords": []})
            entry["keywords"].extend(t.strip() for t in kws.split("、") if t.strip())
    return facility_map, distinction_note


def _match_facility_extras(
    item: dict, facility_map: dict[str, dict], distinction_note: str
) -> list[str]:
    """Attach relevant facility supplement keywords and subtypes to a catalog item."""
    name_fields = " ".join([item["l2"], item["l3"]])
    extras: list[str] = []

    # Ordered exact mappings so e.g. 路灯井盖 does not absorb 路灯/灯杆 subtypes
    exact_rules = [
        ("路灯井盖", ("路灯井盖",)),
        ("景观灯", ("景观灯",)),
        ("射灯/地灯", ("地灯",)),
        ("轮廓灯", ("景观灯",)),
        ("灯笼/挂饰", ("沿街晾挂",)),
        ("路灯", ("路灯(灯杆)",)),
        ("高杆灯", ("路灯(灯杆)",)),
        ("灯杆", ("路灯(灯杆)", "立杆(线杆)")),
        ("广告牌", ("违法违规设置广告", "临时广告")),
        ("店招店牌", ("招牌标识", "户外招牌设置不规范")),
        ("广告招牌", ("招牌标识", "户外招牌设置不规范", "临时广告")),
        ("公共座椅", ("街头座椅",)),
        ("垃圾箱", ("垃圾箱", "垃圾桶管理不规范")),
        ("公共厕所", ("公厕设施设备", "公厕养护管理")),
        ("健身器材", ("健身设施",)),
        ("儿童游乐设施", ("健身设施",)),
        ("休闲设施", ("街头座椅", "健身设施")),
    ]

    matched_keys = []
    for fkey, targets in exact_rules:
        if any(t == item["l2"] or t == item["l3"] or t in name_fields for t in targets):
            matched_keys.append(fkey)

    for fkey in matched_keys:
        data = facility_map.get(fkey)
        if not data:
            continue
        extras.extend(data["tags"])
        extras.extend(data["subtypes"])
        extras.extend(data["keywords"])

    if item["l2"] in ("景观灯", "路灯(灯杆)") and distinction_note:
        item["note"] = f"{item['note']}；{distinction_note}" if item["note"] else distinction_note

    return list(dict.fromkeys(extras))


def parse_catalog(
    skill_md_path: Path = DEFAULT_SKILL_MD,
    facility_md_path: Path = DEFAULT_FACILITY_MD,
) -> dict:
    """Parse SKILL.md and optional facility supplement into a structured catalog dictionary."""
    raw_text = skill_md_path.read_text(encoding="utf-8")
    facility_map, distinction_note = (
        _parse_facility_supplement(facility_md_path) if facility_md_path.exists() else ({}, "")
    )
    return parse_markdown_text(raw_text, facility_map=facility_map, distinction_note=distinction_note)


def parse_markdown_text(
    raw_text: str,
    facility_map: dict[str, dict] | None = None,
    distinction_note: str = "",
) -> dict:
    """Parse taxonomy markdown string into a structured catalog dictionary."""
    lines = raw_text.splitlines()
    facility_map = facility_map or {}

    sector = ""
    l1_code = ""
    l1_name = ""
    subcat = ""
    headers: list[str] = []
    prev_l2 = ""
    items: list[dict] = []
    sectors_meta: list[dict] = []
    l1_meta: dict[str, dict] = {}

    for raw in lines:
        line = raw.strip()
        m_sec = SECTOR_RE.match(line)
        if m_sec:
            sector = m_sec.group(1).strip()
            sectors_meta.append({"name": sector, "code_range": m_sec.group(2).strip()})
            l1_code = ""
            l1_name = ""
            subcat = ""
            prev_l2 = ""
            continue

        m_l1 = L1_RE.match(line)
        if m_l1:
            l1_code = m_l1.group(1).strip()
            l1_name = m_l1.group(2).strip()
            subcat = ""
            prev_l2 = ""
            l1_meta[l1_code] = {
                "code": l1_code,
                "name": l1_name,
                "sector": sector,
                "count": 0,
            }
            continue

        m_sub = SUBCAT_RE.match(line)
        if m_sub:
            subcat = m_sub.group(1).strip()
            prev_l2 = ""
            continue

        if not (sector and l1_code and line.startswith("|")):
            continue
        if line.startswith("|---") or line.startswith("|:---"):
            continue

        cols = [c.strip() for c in line.strip("|").split("|")]
        if cols[0] in ("序号", "二级标签"):
            headers = cols
            prev_l2 = ""
            continue

        if (
            len(cols) >= 2
            and cols[0].startswith("**")
            and cols[0].endswith("**")
            and all(c == "" for c in cols[1:])
        ):
            subcat = cols[0].strip("*").strip()
            prev_l2 = ""
            continue

        seq = ""
        l2 = ""
        l3 = ""
        note = ""

        if headers == ["二级标签", "备注"]:
            l2 = _clean_cell(cols[0])
            note = _clean_cell(cols[1]) if len(cols) > 1 else ""
        elif headers == ["二级标签", "三级标签", "备注"]:
            raw_l2 = _clean_cell(cols[0])
            l2 = raw_l2 or prev_l2
            if raw_l2:
                prev_l2 = raw_l2
            l3 = _clean_cell(cols[1]) if len(cols) > 1 else ""
            note = _clean_cell(cols[2]) if len(cols) > 2 else ""
        elif headers == ["序号", "二级标签", "备注"]:
            seq = _clean_cell(cols[0])
            l2 = _clean_cell(cols[1]) if len(cols) > 1 else ""
            note = _clean_cell(cols[2]) if len(cols) > 2 else ""
        elif headers == ["序号", "二级标签", "三级标签", "备注"]:
            seq = _clean_cell(cols[0])
            raw_l2 = _clean_cell(cols[1]) if len(cols) > 1 else ""
            l2 = raw_l2 or prev_l2
            if raw_l2:
                prev_l2 = raw_l2
            l3 = _clean_cell(cols[2]) if len(cols) > 2 else ""
            note = _clean_cell(cols[3]) if len(cols) > 3 else ""

        if not l2 and subcat:
            l2 = subcat

        item = {
            "id": f"{l1_code}-{seq or len(items) + 1:0>3}",
            "seq": seq,
            "sector": sector,
            "l1_code": l1_code,
            "l1_name": l1_name,
            "subcat": subcat,
            "l2": l2,
            "l3": l3,
            "note": note,
        }
        item["keywords"] = _match_facility_extras(item, facility_map, distinction_note)

        path_parts = [sector, f"{l1_code} {l1_name}"]
        if subcat and subcat != l2:
            path_parts.append(subcat)
        if l2:
            path_parts.append(l2)
        if l3:
            path_parts.append(l3)
        item["path"] = " > ".join(path_parts)

        items.append(item)
        l1_meta[l1_code]["count"] += 1

    return {
        "title": "社会治理数字化平台事件标签分类指导目录（2024年试行版）",
        "source": "2024年事件类型库",
        "total_items": len(items),
        "sectors": sectors_meta,
        "l1_categories": sorted(l1_meta.values(), key=lambda x: x["code"]),
        "items": items,
    }


def main() -> None:
    catalog = parse_catalog()
    DEFAULT_OUT.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_OUT.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"Built {DEFAULT_OUT}: {len(catalog['sectors'])} sectors, "
        f"{len(catalog['l1_categories'])} L1 categories, {catalog['total_items']} items."
    )


if __name__ == "__main__":
    main()
