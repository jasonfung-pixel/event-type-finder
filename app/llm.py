"""Optional OpenAI-compatible text and vision classifier with report optimization."""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from app.search import SearchIndex, assign_match_scores, search_items

IMAGE_DATA_URL_RE = re.compile(r"^data:image/(png|jpeg|jpg|webp|gif);base64,([A-Za-z0-9+/=\s]+)$")
MAX_IMAGE_BYTES = 4 * 1024 * 1024  # 4 MB decoded binary limit
TEXT_ONLY_MODELS = {"deepseek-chat", "deepseek-reasoner", "deepseek-v4-pro"}
LOCATION_HINT_RE = re.compile(r"(小区|社区|村|路|街|巷|号|栋|幢|单元|室|广场|公园|门口|楼下|桥|河)")


@dataclass
class LLMConfig:
    """Configuration for optional OpenAI-compatible text or vision API."""

    api_key: str
    base_url: str
    model: str
    timeout: int = 30

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    @classmethod
    def from_env(cls) -> "LLMConfig":
        api_key = (
            os.environ.get("LLM_API_KEY")
            or os.environ.get("DEEPSEEK_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
            or ""
        ).strip()
        default_base = (
            "https://api.deepseek.com/v1"
            if os.environ.get("DEEPSEEK_API_KEY") and not os.environ.get("LLM_API_KEY")
            else "https://api.openai.com/v1"
        )
        default_model = "deepseek-flash" if "deepseek" in default_base else "gpt-4o-mini"
        base_url = os.environ.get("LLM_BASE_URL", default_base).rstrip("/")
        model = os.environ.get("LLM_MODEL", default_model).strip()
        try:
            timeout = int(os.environ.get("LLM_TIMEOUT", "30"))
        except ValueError:
            timeout = 30
        return cls(api_key=api_key, base_url=base_url, model=model, timeout=timeout)

    @classmethod
    def vision_from_env(cls) -> "LLMConfig":
        """Load dedicated VISION_* config, falling back to multimodal-capable LLM_* settings."""
        explicit_key = os.environ.get("VISION_API_KEY", "").strip()
        explicit_model = os.environ.get("VISION_MODEL", "").strip()
        explicit_base = os.environ.get("VISION_BASE_URL", "").strip()

        llm_cfg = cls.from_env()
        if explicit_key or explicit_model:
            api_key = explicit_key or llm_cfg.api_key
            base_url = (explicit_base or llm_cfg.base_url or "https://api.openai.com/v1").rstrip("/")
            model = explicit_model or "gpt-4o-mini"
            try:
                timeout = int(os.environ.get("VISION_TIMEOUT", str(max(llm_cfg.timeout, 45))))
            except ValueError:
                timeout = 45
            return cls(api_key=api_key, base_url=base_url, model=model, timeout=timeout)

        if llm_cfg.enabled and llm_cfg.model.lower() not in TEXT_ONLY_MODELS:
            return cls(
                api_key=llm_cfg.api_key,
                base_url=llm_cfg.base_url,
                model=llm_cfg.model,
                timeout=max(llm_cfg.timeout, 45),
            )

        return cls(api_key="", base_url="", model="", timeout=45)

    @classmethod
    def from_override(cls, base: "LLMConfig", override: dict | None) -> "LLMConfig":
        """Build an effective LLMConfig by applying optional per-request user overrides."""
        if not isinstance(override, dict):
            return base
        api_key = str(override.get("api_key", "")).strip()
        raw_url = str(override.get("base_url", "")).strip()
        model = str(override.get("model", "")).strip()
        if not (api_key or raw_url or model):
            return base

        eff_key = api_key or base.api_key
        eff_url = (raw_url or base.base_url or "https://api.deepseek.com/v1").rstrip("/")
        parsed = urllib.parse.urlparse(eff_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("模型 Base URL 格式无效，需以 http:// 或 https:// 开头。")
        eff_model = model or base.model or "deepseek-flash"
        return cls(
            api_key=eff_key,
            base_url=eff_url,
            model=eff_model,
            timeout=max(base.timeout, 45),
        )


def validate_image_data_url(image_data_url: str) -> str:
    """Validate base64 image data URL format and byte size; return normalized URL."""
    cleaned = image_data_url.strip()
    m = IMAGE_DATA_URL_RE.match(cleaned)
    if not m:
        raise ValueError("图片格式仅支持 PNG/JPEG/WEBP/GIF 的 Base64 Data URL")
    mime_sub, b64_payload = m.group(1), re.sub(r"\s+", "", m.group(2))
    try:
        raw_bytes = base64.b64decode(b64_payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("图片 Base64 数据无效") from exc
    if not raw_bytes:
        raise ValueError("图片内容不能为空")
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("图片解码后超过 4MB 限制，请压缩后重试")
    return f"data:image/{mime_sub};base64,{b64_payload}"


def _call_chat_completions(config: LLMConfig, messages: list[dict]) -> str:
    """Send a chat completion request (text or multimodal) using standard library urllib."""
    url = f"{config.base_url}/chat/completions"
    payload = {
        "model": config.model,
        "messages": messages,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {config.api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=config.timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return body["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            err_raw = exc.read().decode("utf-8", errors="ignore")[:240]
            if err_raw:
                detail = f": {err_raw}"
        except OSError:
            pass
        raise urllib.error.URLError(f"HTTP {exc.code}{detail}") from exc


def _parse_llm_json(raw_content: str) -> dict:
    """Parse JSON returned by LLM, stripping markdown code fences if present."""
    text = raw_content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3:
            text = "\n".join(lines[1:-1]).strip()
    return json.loads(text)


REPORT_WRITING_RULES = (
    "将用户的口语描述、现场速记或识图信息，润色优化为适合直接在基层智治（社会治理数字化）平台「事件描述」栏提交的标准上报文本（70~150字）：\n"
    "1. 要素齐全：发现情形 + 点位/对象 + 具体问题描述与安全/治理隐患影响 + 现场已采取的初步措施（如现场核查、拍照留痕、劝导提示或设置警示）+ 建议协同处置方向；\n"
    "2. 客观平实：用基层网格治理实务语言，简洁明了、条理清晰，**严禁编造输入中不存在的时间、门牌号、当事人姓名或检测数值**；\n"
    "3. 若输入缺少具体小区、道路或楼栋点位，请在描述开头用「【请补充具体小区/楼栋点位】」提示。"
)


def _clamp_score(value, fallback: int) -> int:
    """Coerce an integer 0-100 score safely."""
    try:
        num = int(round(float(value)))
    except (TypeError, ValueError):
        return fallback
    return max(0, min(100, num))


def _build_local_report_text(
    query: str,
    top_item: dict | None,
    scene_desc: str = "",
) -> str:
    """Build a practical Ningbo community grid-worker event report template locally."""
    facts = "，".join(part for part in (query.strip(), scene_desc.strip()) if part)
    if not facts:
        return ""
    loc_prefix = "" if LOCATION_HINT_RE.search(facts) else "【请补充具体点位/楼栋】"
    tag_hint = ""
    if top_item:
        leaf = top_item.get("l3") or top_item.get("l2") or top_item.get("l1_name")
        tag_hint = f"初步对照「{top_item['l1_name']}-{leaf}」类别，"
    return (
        f"网格巡查发现：{loc_prefix}{facts}。{tag_hint}"
        "现场存在相关管理或安全隐患，网格员已现场核查并拍照留痕，"
        "现上报平台流转，请相关职能部门（或物业）协同核实处置。"
    )


def _build_top_choices(items: list[dict], limit: int = 3) -> list[dict]:
    """Extract up to 3 top-scored items with explicit rank 1..3 and monotonic match_score."""
    choices: list[dict] = []
    prev_score = 100
    for idx, item in enumerate(items[:limit], 1):
        score = int(item.get("match_score", 60))
        if idx > 1 and score > prev_score:
            score = max(10, prev_score - 1)
        prev_score = score
        choices.append({**item, "rank": idx, "match_score": score})
    return choices


def _rerank_candidates(
    index: SearchIndex,
    query_text: str,
    local_hits: list[dict],
    cfg: LLMConfig,
    sender,
    limit: int,
    selected_item: dict | None = None,
) -> tuple[str, str, list[dict]]:
    """Ask LLM to score top-3 grounded catalog IDs and write a standardized report."""
    catalog, all_items, items_by_id = index.snapshot()
    pool = local_hits[:25] if local_hits else all_items[:25]
    if selected_item and all(x["id"] != selected_item["id"] for x in pool):
        pool = [selected_item, *pool[:24]]

    candidate_lines = [
        f"- id={item['id']} | 路径={item['path']}"
        + (f" | 备注={item['note']}" if item["note"] else "")
        for item in pool
    ]
    l1_overview = "、".join(f"{c['code']}{c['name']}" for c in catalog["l1_categories"])
    selected_note = (
        f"\n已指定优先按分类 id={selected_item['id']}（{selected_item['path']}）撰写上报描述，请把该分类作为首选。"
        if selected_item
        else ""
    )
    system_prompt = (
        "你是基层智治（社会治理数字化）平台的资深事件上报与分类助手。\n"
        "请完成两项任务：\n"
        f"1. 【报事件描述优化】{REPORT_WRITING_RULES}\n"
        "2. 【事件类型打分（严格给3个选择）】必须严格从给定候选目录条目中按匹配度从高到低选出 **3 个**候选分类（禁止编造目录外 id），并给出 0~100 整数评分（score）。\n"
        f"全部一级标签参考：{l1_overview}{selected_note}\n"
        "请返回严格 JSON：\n"
        '{"summary": "一句话分类判断", '
        '"optimized_description": "可直接复制上报的标准事件描述", '
        '"matches": [{"id": "候选id", "score": 95, "confidence": "高|中|低", "reason": "简短判别理由"}]}'
    )
    user_prompt = f"原始事件信息：{query_text}\n\n候选条目：\n" + "\n".join(candidate_lines)

    raw = sender(
        cfg,
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    parsed = _parse_llm_json(raw)
    llm_results: list[dict] = []
    seen_ids: set[str] = set()

    if selected_item:
        seen_ids.add(selected_item["id"])
        llm_results.append(
            {
                **selected_item,
                "score": 100.0,
                "match_score": 98,
                "matched_terms": [],
                "ai_reason": "已按你选定的事件类型生成专属上报描述。",
                "confidence": "高",
                "ai_picked": True,
            }
        )

    for match in parsed.get("matches", []):
        item_id = str(match.get("id", "")).strip()
        item = items_by_id.get(item_id)
        if not item or item_id in seen_ids:
            continue
        seen_ids.add(item_id)
        default_pct = max(55, 92 - len(llm_results) * 12)
        pct = _clamp_score(match.get("score"), default_pct)
        llm_results.append(
            {
                **item,
                "score": float(pct),
                "match_score": pct,
                "matched_terms": [],
                "ai_reason": str(match.get("reason", "")).strip(),
                "confidence": str(match.get("confidence", "中")).strip(),
                "ai_picked": True,
            }
        )

    # Pad from local hits so we always have at least 3 choices when candidates exist
    for item in local_hits:
        if item["id"] not in seen_ids and len(llm_results) < max(limit, 3):
            seen_ids.add(item["id"])
            if len(llm_results) < 3 and llm_results:
                prev_pct = int(llm_results[-1].get("match_score", 70))
                padded_pct = min(int(item.get("match_score", 60)), max(30, prev_pct - 6))
                llm_results.append({**item, "match_score": padded_pct})
            else:
                llm_results.append(item)

    optimized_desc = str(parsed.get("optimized_description", "")).strip()
    if not optimized_desc:
        optimized_desc = _build_local_report_text(query_text, llm_results[0] if llm_results else None)

    return str(parsed.get("summary", "")).strip(), optimized_desc, llm_results[:limit]


def _analyze_image_scene(
    index: SearchIndex,
    image_data_url: str,
    user_query: str,
    vision_cfg: LLMConfig,
    sender,
) -> dict:
    """Use Vision LLM to extract visual scene description, facility clues, and likely L1 codes."""
    catalog, _, _ = index.snapshot()
    l1_overview = "、".join(f"{c['code']}{c['name']}" for c in catalog["l1_categories"])
    system_prompt = (
        "你是基层智治网格巡查识图助手。请仔细观察现场图片（包括井盖/招牌上的文字、设施破损、违规行为、安全隐患等），"
        "提取有助于匹配社会治理事件目录的关键信息。\n"
        f"可选一级分类：{l1_overview}\n"
        "请返回严格 JSON："
        '{"scene_description": "客观描述图片中的主体问题、文字字样与环境（30~80字）", '
        '"keywords": ["关键词1", "关键词2", "关键词3"], '
        '"l1_codes": ["09"]}'
    )
    text_part = (
        f"补充文字说明：{user_query.strip()}"
        if user_query.strip()
        else "请直接根据图片识别可能涉及的城市治理或社区网格事件。"
    )
    raw = sender(
        vision_cfg,
        [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": text_part},
                    {"type": "image_url", "image_url": {"url": image_data_url}},
                ],
            },
        ],
    )
    parsed = _parse_llm_json(raw)
    scene_desc = str(parsed.get("scene_description", "")).strip()
    keywords = [str(k).strip() for k in parsed.get("keywords", []) if str(k).strip()][:8]
    l1_codes = [str(c).strip().zfill(2) for c in parsed.get("l1_codes", []) if str(c).strip()][:3]
    return {
        "scene_description": scene_desc,
        "keywords": keywords,
        "l1_codes": l1_codes,
    }


def test_model_connection(
    config: LLMConfig,
    role: str = "text",
    transport=None,
) -> dict:
    """Verify whether an OpenAI-compatible text or vision model config responds cleanly."""
    if not config.enabled:
        return {"ok": False, "role": role, "model": config.model, "error": "请填写 API Key。"}
    sender = transport or _call_chat_completions
    try:
        sender(
            config,
            [
                {"role": "system", "content": "请返回严格 JSON：{\"ok\": true}"},
                {"role": "user", "content": "连通性检测"},
            ],
        )
        return {
            "ok": True,
            "role": role,
            "model": config.model,
            "message": f"连通正常（模型：{config.model}）",
        }
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "role": role,
            "model": config.model,
            "error": f"连接失败：{exc}",
        }


def optimize_event_description(
    index: SearchIndex,
    query: str = "",
    current_text: str = "",
    instruction: str = "",
    selected_id: str = "",
    use_llm: bool = True,
    config: LLMConfig | None = None,
    transport=None,
) -> dict:
    """Rewrite or re-optimize event text into a ready-to-copy governance report."""
    cfg = config or LLMConfig.from_env()
    sender = transport or _call_chat_completions
    _, _, items_by_id = index.snapshot()
    selected_item = items_by_id.get(selected_id.strip()) if selected_id else None
    cleaned_query = query.strip()
    cleaned_current = current_text.strip()
    cleaned_inst = instruction.strip()
    base_fact = cleaned_query or cleaned_current

    if not base_fact:
        return {
            "mode": "local",
            "model": cfg.model if cfg.enabled else "",
            "summary": "请先输入事件描述或待优化文本。",
            "optimized_description": "",
            "llm_enabled": cfg.enabled,
        }

    if not (use_llm and cfg.enabled):
        fallback_text = cleaned_current or _build_local_report_text(base_fact, selected_item)
        if cleaned_inst and fallback_text:
            fallback_text = f"{fallback_text}（已附优化要求：{cleaned_inst}）"
        return {
            "mode": "local",
            "model": "",
            "summary": "未启用 AI 文字模型，已按标准上报模板整理描述。",
            "optimized_description": fallback_text,
            "llm_enabled": cfg.enabled,
        }

    type_hint = (
        f"\n当前选定事件类型参考：{selected_item['path']}"
        + (f"（备注：{selected_item['note']}）" if selected_item["note"] else "")
        + "。请让上报描述与处置建议贴合该分类。"
        if selected_item
        else ""
    )
    reopt_hint = (
        "\n当前处于【再优化】模式：请在保留事实（严禁编造时间、地点、门牌、姓名等未提供事实）的前提下，"
        "重点严格按照用户给出的「附加优化要求」改写当前版本，输出全新润色后的上报描述。"
        if (cleaned_current or cleaned_inst)
        else ""
    )
    system_prompt = (
        "你是基层智治（社会治理数字化）平台的资深事件上报润色助手。\n"
        f"请{REPORT_WRITING_RULES}{type_hint}{reopt_hint}\n"
        "请返回严格 JSON：\n"
        '{"summary": "一句话优化说明", '
        '"optimized_description": "优化后可直接复制上报的完整描述文本"}'
    )
    prompt_parts = []
    if cleaned_query:
        prompt_parts.append(f"原始事件信息：{cleaned_query}")
    if cleaned_current:
        prompt_parts.append(f"当前待优化文本：{cleaned_current}")
    if cleaned_inst:
        prompt_parts.append(f"附加优化要求：{cleaned_inst}")
    elif cleaned_current:
        prompt_parts.append("附加优化要求：请在保留事实基础上，换一种更清晰精炼、可直接上报的表述重新润色。")
    user_prompt = "\n".join(prompt_parts)

    try:
        raw = sender(
            cfg,
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        parsed = _parse_llm_json(raw)
        optimized_desc = str(parsed.get("optimized_description", "")).strip()
        if not optimized_desc:
            optimized_desc = cleaned_current or _build_local_report_text(base_fact, selected_item)
        summary = str(parsed.get("summary", "")).strip() or (
            f"已按新要求使用文字模型（{cfg.model}）完成再优化。"
            if (cleaned_current or cleaned_inst)
            else f"已使用文字模型（{cfg.model}）优化完成。"
        )
        return {
            "mode": "llm",
            "model": cfg.model,
            "summary": summary,
            "optimized_description": optimized_desc,
            "llm_enabled": True,
        }
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError) as exc:
        return {
            "mode": "local_fallback",
            "model": cfg.model,
            "summary": f"文字模型调用失败，已保留可用模板文本（{exc}）。",
            "optimized_description": cleaned_current or _build_local_report_text(base_fact, selected_item),
            "llm_enabled": cfg.enabled,
        }


def classify_event(
    index: SearchIndex,
    query: str = "",
    sector: str = "",
    l1_code: str = "",
    use_llm: bool = True,
    limit: int = 12,
    image_data_url: str = "",
    selected_id: str = "",
    config: LLMConfig | None = None,
    vision_config: LLMConfig | None = None,
    transport=None,
) -> dict:
    """Classify text/image input, optimize Ningbo grid report text, and return Top-3 scored choices."""
    cfg = config or LLMConfig.from_env()
    v_cfg = vision_config or LLMConfig.vision_from_env()
    sender = transport or _call_chat_completions
    _, _, items_by_id = index.snapshot()
    selected_item = items_by_id.get(selected_id.strip()) if selected_id else None

    has_image = bool(image_data_url.strip())
    if has_image:
        normalized_image = validate_image_data_url(image_data_url)
        if not (use_llm and v_cfg.enabled):
            local_hits = (
                search_items(index, query, sector=sector, l1_code=l1_code, limit=max(limit, 3))
                if query.strip()
                else []
            )
            top_choices = _build_top_choices(local_hits)
            hint = (
                "当前未配置支持视觉的多模态 API Key，已按附带文字为你完成本地打分与描述整理。"
                if query.strip()
                else "当前未配置支持视觉的多模态 API Key，暂无法直接识别图片；请先输入文字关键词检索。"
            )
            return {
                "mode": "local_no_vision",
                "summary": hint,
                "optimized_description": _build_local_report_text(
                    query, selected_item or (top_choices[0] if top_choices else None)
                ),
                "top_choices": top_choices,
                "results": local_hits[:limit],
                "llm_enabled": cfg.enabled,
                "vision_enabled": v_cfg.enabled,
            }

        try:
            scene = _analyze_image_scene(index, normalized_image, query, v_cfg, sender)
            combined_query = " ".join(
                part for part in [query.strip(), scene["scene_description"], *scene["keywords"]] if part
            )
            local_hits = search_items(
                index, combined_query, sector=sector, l1_code=l1_code, limit=max(limit, 25)
            )
            if not l1_code and scene["l1_codes"]:
                for item in local_hits:
                    if item["l1_code"] in scene["l1_codes"]:
                        item["score"] = round(item["score"] + 4.0, 2)
                local_hits.sort(
                    key=lambda x: (-x["score"], int(x["seq"] or 9999), x["id"])
                )
                local_hits = assign_match_scores(local_hits, has_query=True)

            rerank_cfg = cfg if cfg.enabled else v_cfg
            combined_prompt = (
                f"{query.strip()}（图片识别现场：{scene['scene_description']}）"
                if query.strip()
                else f"图片识别现场：{scene['scene_description']}"
            )
            summary, optimized_desc, results = _rerank_candidates(
                index,
                combined_prompt,
                local_hits,
                rerank_cfg,
                sender,
                max(limit, 3),
                selected_item=selected_item,
            )
            return {
                "mode": "vision_llm",
                "summary": summary or f"已识图：{scene['scene_description']}",
                "optimized_description": optimized_desc,
                "image_analysis": scene,
                "top_choices": _build_top_choices(results),
                "results": results[:limit],
                "llm_enabled": cfg.enabled,
                "vision_enabled": True,
            }
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError) as exc:
            local_hits = (
                search_items(index, query, sector=sector, l1_code=l1_code, limit=max(limit, 3))
                if query.strip()
                else []
            )
            top_choices = _build_top_choices(local_hits)
            return {
                "mode": "local_fallback",
                "summary": f"识图接口调用失败，已回退本地检索（{exc}）。",
                "optimized_description": _build_local_report_text(
                    query, selected_item or (top_choices[0] if top_choices else None)
                ),
                "top_choices": top_choices,
                "results": local_hits[:limit],
                "llm_enabled": cfg.enabled,
                "vision_enabled": v_cfg.enabled,
            }

    local_hits = search_items(index, query, sector=sector, l1_code=l1_code, limit=max(limit, 25))
    if not query.strip():
        return {
            "mode": "local",
            "summary": "",
            "optimized_description": "",
            "top_choices": [],
            "results": local_hits[:limit],
            "llm_enabled": cfg.enabled,
            "vision_enabled": v_cfg.enabled,
        }

    if not (use_llm and cfg.enabled):
        top_choices = _build_top_choices(local_hits)
        return {
            "mode": "local",
            "summary": "已启用本地关键词与网格近义词智能打分匹配。",
            "optimized_description": _build_local_report_text(
                query, selected_item or (top_choices[0] if top_choices else None)
            ),
            "top_choices": top_choices,
            "results": local_hits[:limit],
            "llm_enabled": cfg.enabled,
            "vision_enabled": v_cfg.enabled,
        }

    try:
        summary, optimized_desc, llm_results = _rerank_candidates(
            index,
            query,
            local_hits,
            cfg,
            sender,
            max(limit, 3),
            selected_item=selected_item,
        )
        if llm_results:
            return {
                "mode": "llm",
                "summary": summary,
                "optimized_description": optimized_desc,
                "top_choices": _build_top_choices(llm_results),
                "results": llm_results[:limit],
                "llm_enabled": True,
                "vision_enabled": v_cfg.enabled,
            }
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError) as exc:
        top_choices = _build_top_choices(local_hits)
        return {
            "mode": "local_fallback",
            "summary": f"AI 接口暂不可用，已自动切换为本地智能检索（{exc}）。",
            "optimized_description": _build_local_report_text(
                query, selected_item or (top_choices[0] if top_choices else None)
            ),
            "top_choices": top_choices,
            "results": local_hits[:limit],
            "llm_enabled": cfg.enabled,
            "vision_enabled": v_cfg.enabled,
        }

    top_choices = _build_top_choices(local_hits)
    return {
        "mode": "local_fallback",
        "summary": "AI 未匹配到有效候选，已返回本地检索结果。",
        "optimized_description": _build_local_report_text(
            query, selected_item or (top_choices[0] if top_choices else None)
        ),
        "top_choices": top_choices,
        "results": local_hits[:limit],
        "llm_enabled": cfg.enabled,
        "vision_enabled": v_cfg.enabled,
    }
