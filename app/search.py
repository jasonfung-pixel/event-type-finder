"""Local keyword, n-gram, and domain-synonym search engine for governance event types."""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "catalog.json"

SPLIT_RE = re.compile(r"[\s,，。；;、/\\|()（）【】\[\]\"'“”‘’!！?？:：]+")
CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
ALNUM_RE = re.compile(r"[a-zA-Z0-9]+")

# Query-time colloquial expansions: user phrase -> canonical catalog phrases
QUERY_SYNONYMS: dict[str, tuple[str, ...]] = {
    "电瓶车": ("电动车", "电瓶车", "非机动车"),
    "电动车": ("电动车", "电瓶车", "非机动车"),
    "飞线": ("电动车违规充电", "电气线路", "私拉乱接"),
    "充电": ("电动车违规充电", "充电桩"),
    "楼道": ("电瓶车楼道内违规停放", "乱堆物堆料"),
    "牛皮癣": ("非法涂写张贴小广告", "小广告"),
    "小广告": ("非法涂写张贴小广告", "街头擅自散发小广告", "金融小广告"),
    "摆摊": ("店外(占道)经营", "街面无照经营游商"),
    "游商": ("街面无照经营游商", "店外(占道)经营"),
    "占道": ("店外(占道)经营", "施工占道", "占道废品收购", "消防通道", "乱停放"),
    "噪音": ("噪声污染", "商业噪音", "施工噪声", "生活噪声", "装修噪声", "娱乐噪声"),
    "噪声": ("噪声污染", "商业噪音", "施工噪声", "生活噪声", "装修噪声", "娱乐噪声"),
    "吵": ("噪声", "商业噪音", "生活噪声", "娱乐噪声", "装修噪声"),
    "扰民": ("噪声", "油烟", "犬只"),
    "广场舞": ("娱乐噪声", "噪声污染"),
    "烧烤": ("餐饮油烟污染", "油烟污染", "店外(占道)经营"),
    "餐馆": ("餐饮油烟污染", "油烟污染", "餐厨垃圾", "食品卫生"),
    "饭店": ("餐饮油烟污染", "油烟污染", "餐厨垃圾", "食品卫生"),
    "油烟": ("餐饮油烟污染", "油烟污染"),
    "漏水": ("自来水管破裂", "污水横流", "空调外机低挂", "下水道堵塞或损坏"),
    "爆管": ("自来水管破裂", "燃气管道破裂", "热力管道破裂"),
    "水管": ("自来水管破裂", "上水井盖"),
    "停水": ("自来水管破裂", "次生问题", "公厕养护管理"),
    "停电": ("电力设施", "次生问题"),
    "下水道": ("下水道堵塞或损坏", "雨水设施堵塞", "化粪池满溢"),
    "堵塞": ("下水道堵塞或损坏", "雨水设施堵塞", "消防通道"),
    "化粪池": ("化粪池", "化粪池满溢"),
    "违停": ("机动车路面违停", "非机动车乱停放"),
    "乱停": ("机动车路面违停", "非机动车乱停放", "电瓶车楼道内违规停放"),
    "僵尸车": ("废弃车辆(僵尸车)", "废弃非机动车辆"),
    "违建": ("违法搭建", "违规改变房屋结构"),
    "搭棚": ("违法搭建",),
    "讨薪": ("欠薪纠纷", "劳动人事(就业)纠纷"),
    "拖欠工资": ("欠薪纠纷", "劳动人事(就业)纠纷"),
    "拖欠": ("欠薪纠纷", "劳动人事(就业)纠纷"),
    "薪资": ("欠薪纠纷", "劳动人事(就业)纠纷"),
    "工钱": ("欠薪纠纷", "劳动人事(就业)纠纷"),
    "农民工": ("欠薪纠纷", "劳动人事(就业)纠纷"),
    "工资": ("欠薪纠纷", "劳动人事(就业)纠纷"),
    "欠薪": ("欠薪纠纷",),
    "工伤": ("工伤纠纷",),
    "物业": ("物业管理纠纷", "擅自改建、占用物业共用部位", "岗亭"),
    "电梯": ("物业管理纠纷", "特种设备隐患"),
    "遛狗": ("犬只管理不规范",),
    "狗": ("犬只管理不规范",),
    "犬": ("犬只管理不规范",),
    "垃圾": ("暴露垃圾", "垃圾箱", "垃圾未分类", "积存垃圾渣土", "违法焚烧垃圾"),
    "臭": ("化粪池满溢", "污水横流", "暴露垃圾", "河湖水质异常、水体黑臭"),
    "异味": ("油烟污染", "化粪池满溢", "污水横流", "工业废气污染"),
    "传单": ("街头擅自散发小广告", "非法涂写张贴小广告"),
    "私搭乱建": ("违法搭建", "违规改变房屋结构"),
    "不亮": ("路灯(灯杆)", "景观灯", "安全出口指示灯破损、脱落、缺失"),
    "独居老人": ("家庭异动求助类", "高龄空巢老人", "居家养老"),
    "空巢老人": ("家庭异动求助类", "高龄空巢老人"),
    "老人": ("家庭异动求助类", "老龄殡葬"),
    "残疾": ("家庭异动求助类", "残疾人家庭"),
    "低保": ("家庭异动求助类", "生活困难救助类"),
    "家暴": ("家暴救助", "家庭婚姻纠纷"),
    "诈骗": ("诈骗类", "非法集资"),
    "煤气": ("燃气", "液化石油气", "燃气管道破裂"),
    "燃气": ("燃气", "燃气管道破裂", "燃气井盖", "燃气调压站"),
    "液化气": ("液化石油气", "重大危险源"),
    "消防": ("消防安全", "消防通道", "消火栓", "灭火器", "消防应急"),
    "火灾": ("山林火灾隐患", "电力设施着火", "消防应急", "消防安全"),
    "门头": ("招牌标识", "户外招牌设置不规范"),
    "招牌": ("招牌标识", "户外招牌设置不规范"),
    "店招": ("招牌标识", "户外招牌设置不规范"),
    "亮化": ("景观灯", "景观照明"),
    "路灯": ("路灯(灯杆)", "路灯井盖"),
    "景观灯": ("景观灯", "地灯"),
    "砍树": ("乱砍乱伐偷伐林木", "毁绿占绿"),
    "绿化": ("毁绿占绿", "行道树、绿地树木", "绿地脏乱", "绿化弃料"),
    "采沙": ("水域秩序", "非法采矿/采沙"),
    "河道": ("河道标志", "擅自填堵河道", "水域秩序", "水体污染"),
    "黑臭": ("河湖水质异常、水体黑臭",),
    "溺水": ("防溺水",),
    "积水": ("道路(桥涵)积水", "社区(村落)内涝"),
    "内涝": ("社区(村落)内涝", "道路(桥涵)积水"),
    "渣土": ("违章运输渣土", "无证消纳、乱倒渣土", "积存垃圾渣土"),
    "电信": ("通讯(网络)井盖", "通讯交接箱"),
    "移动": ("通讯(网络)井盖",),
    "联通": ("通讯(网络)井盖",),
    "网通": ("通讯(网络)井盖",),
    "自来水": ("上水井盖", "自来水管破裂"),
    "偷盗": ("违法犯罪线索",),
    "打架": ("违法犯罪线索", "邻里纠纷"),
    "邻里": ("邻里纠纷",),
    "装修": ("装修噪声", "住宅违法装修"),
    "空调": ("空调外机低挂(脏乱、滴水)",),
    "假冒": ("假冒伪劣", "生产、销售假药、劣药", "商标侵权"),
    "过期食品": ("食品卫生问题", "消费问题"),
    "代办": ("手续代办", "政务代办"),
    "企业": ("企业服务", "企业安全生产资质不全"),
}


@dataclass
class SearchIndex:
    """In-memory catalog wrapper for fast, thread-safe local event-type lookup."""

    catalog: dict
    items: list[dict]
    items_by_id: dict[str, dict]
    _lock: threading.RLock = field(default_factory=threading.RLock, init=False, repr=False, compare=False)

    @classmethod
    def from_file(cls, path: Path = DEFAULT_CATALOG_PATH) -> "SearchIndex":
        catalog = json.loads(path.read_text(encoding="utf-8"))
        items = catalog["items"]
        return cls(
            catalog=catalog,
            items=items,
            items_by_id={item["id"]: item for item in items},
        )

    def replace_catalog(self, catalog: dict) -> None:
        """Hot-swap the in-memory catalog and lookup maps atomically."""
        items = catalog["items"]
        by_id = {item["id"]: item for item in items}
        with self._lock:
            self.catalog = catalog
            self.items = items
            self.items_by_id = by_id

    def snapshot(self) -> tuple[dict, list[dict], dict[str, dict]]:
        """Return a consistent (catalog, items, items_by_id) tuple under lock."""
        with self._lock:
            return self.catalog, list(self.items), dict(self.items_by_id)


def _extract_tokens(query: str) -> tuple[list[str], list[str], list[str]]:
    """Return (direct_terms, expanded_synonyms, cjk_bigrams) for a query string."""
    q = query.strip()
    raw_parts = [p for p in SPLIT_RE.split(q) if p]
    direct_terms: list[str] = []
    for part in raw_parts:
        direct_terms.append(part)
        for m in ALNUM_RE.findall(part):
            if m not in direct_terms:
                direct_terms.append(m)

    # Extract 2..4 char CJK chunks for multi-clause sentences
    bigrams: list[str] = []
    for run in CJK_RUN_RE.findall(q):
        if len(run) <= 6 and run not in direct_terms:
            direct_terms.append(run)
        for size in (3, 2):
            for idx in range(0, max(0, len(run) - size + 1)):
                gram = run[idx : idx + size]
                if gram not in bigrams and gram not in direct_terms:
                    bigrams.append(gram)

    expanded: list[str] = []
    for key, targets in QUERY_SYNONYMS.items():
        if key in q:
            for t in targets:
                if t not in direct_terms and t not in expanded:
                    expanded.append(t)

    return (
        list(dict.fromkeys(direct_terms)),
        list(dict.fromkeys(expanded)),
        bigrams,
    )


def _score_term_fields(item: dict, term: str, weight_scale: float) -> float:
    """Score a single term against weighted catalog fields."""
    t = term.lower()
    score = 0.0
    if t == item["l3"].lower() or t == item["l2"].lower():
        score += 14.0
    elif t in item["l3"].lower():
        score += 7.0
    if t in item["l2"].lower():
        score += 6.0
    if any(t in kw.lower() for kw in item.get("keywords", [])):
        score += 5.0
    if t in item["note"].lower():
        score += 4.5
    if t in item["subcat"].lower():
        score += 3.5
    if t in item["l1_name"].lower():
        score += 2.5
    if t in item["sector"].lower():
        score += 1.5
    return score * weight_scale


def search_items(
    index: SearchIndex,
    query: str,
    sector: str = "",
    l1_code: str = "",
    limit: int = 20,
) -> list[dict]:
    """Rank catalog items against query text with optional sector and L1 filters."""
    q = query.strip()
    _, all_items, _ = index.snapshot()
    candidates = [
        item
        for item in all_items
        if (not sector or item["sector"] == sector)
        and (not l1_code or item["l1_code"] == l1_code)
    ]

    if not q:
        return [
            {**item, "score": 1.0, "matched_terms": []}
            for item in candidates[:limit]
        ]

    direct_terms, expanded, bigrams = _extract_tokens(q)
    scored: list[tuple[float, dict, list[str]]] = []

    for item in candidates:
        score = 0.0
        matched: list[str] = []

        # Exact sequence number or code match
        if q == item["seq"] or q == item["l1_code"] or q == item["id"]:
            score += 200.0
            matched.append(q)

        # Full query substring bonus
        full_haystack = " ".join(
            [item["l1_name"], item["subcat"], item["l2"], item["l3"], item["note"]]
            + item.get("keywords", [])
        ).lower()
        if len(q) >= 2 and q.lower() in full_haystack:
            score += 22.0
            matched.append(q)

        for term in direct_terms:
            if len(term) < 2 and not term.isdigit():
                continue
            pts = _score_term_fields(item, term, 1.0)
            if pts > 0:
                score += pts
                if term not in matched:
                    matched.append(term)

        for syn in expanded:
            pts = _score_term_fields(item, syn, 0.85)
            if pts > 0:
                score += pts
                if syn not in matched:
                    matched.append(f"近义:{syn}")

        # N-gram recall for long natural-language descriptions
        gram_hits = 0
        for gram in bigrams:
            pts = _score_term_fields(item, gram, 0.45)
            if pts > 0:
                score += pts
                gram_hits += 1
                if gram not in matched and len(matched) < 6:
                    matched.append(gram)

        if score > 0:
            # Slight reward for more distinct hits
            score += min(gram_hits, 4) * 0.5
            scored.append((round(score, 2), item, matched))

    scored.sort(key=lambda pair: (-pair[0], int(pair[1]["seq"] or 9999), pair[1]["id"]))
    raw_results = [
        {**item, "score": s, "matched_terms": m[:6]}
        for s, item, m in scored[:limit]
    ]
    return assign_match_scores(raw_results, has_query=True)


def assign_match_scores(results: list[dict], has_query: bool = True) -> list[dict]:
    """Normalize raw retrieval scores into intuitive 0-100 match_score integers."""
    if not results:
        return results
    if not has_query:
        return [{**item, "match_score": 100} for item in results]

    top_raw = max(float(item.get("score", 0.0)) for item in results)
    if top_raw <= 0:
        return [{**item, "match_score": 0} for item in results]

    # Map top raw score to 72..98 depending on match strength (exact hits >= 22 get 92..98)
    if top_raw >= 150:
        top_pct = 99
    elif top_raw >= 25:
        top_pct = min(96, 86 + int((top_raw - 25) / 6))
    elif top_raw >= 12:
        top_pct = 78 + int((top_raw - 12) * 8 / 13)
    else:
        top_pct = max(55, 55 + int(top_raw * 2))

    scored_out: list[dict] = []
    prev_pct = 100
    for idx, item in enumerate(results):
        raw = float(item.get("score", 0.0))
        if idx == 0:
            pct = top_pct
        else:
            ratio = max(0.0, min(1.0, raw / top_raw))
            pct = max(25, min(prev_pct - 1 if prev_pct > 26 else 25, round(top_pct * (0.45 + 0.55 * ratio))))
        prev_pct = pct
        scored_out.append({**item, "match_score": pct})
    return scored_out
