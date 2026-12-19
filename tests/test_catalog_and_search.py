"""Unit and HTTP integration tests for the governance event-type lookup service."""

from __future__ import annotations

import base64
import http.cookiejar
import io
import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

from app.auth import AuthManager, hash_password, verify_password
from app.catalog_manager import _extract_pdf_content, apply_catalog_upload
from app.llm import (
    LLMConfig,
    classify_event,
    optimize_event_description,
    test_model_connection,
    validate_image_data_url,
)
from app.search import SearchIndex, search_items
from app.server import create_server

ROOT_DIR = Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT_DIR / "data" / "catalog.json"

# Minimal valid 1x1 transparent PNG
SAMPLE_PNG_B64 = base64.b64encode(
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\rIDATx\x9cc```\x00\x00\x00\x05\x00\x01"
    b"\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
).decode("ascii")
SAMPLE_DATA_URL = f"data:image/png;base64,{SAMPLE_PNG_B64}"


class CatalogAndSearchTests(unittest.TestCase):
    """Verify catalog integrity and retrieval precision."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.index = SearchIndex.from_file(CATALOG_PATH)

    def test_catalog_completeness(self) -> None:
        cat = self.index.catalog
        self.assertEqual(len(cat["sectors"]), 4)
        self.assertEqual(len(cat["l1_categories"]), 30)
        self.assertEqual(cat["total_items"], 414)
        for item in self.index.items:
            self.assertTrue(item["sector"])
            self.assertTrue(item["l1_name"])
            self.assertTrue(item["path"])

    def test_agriculture_l2_inheritance_and_facility_enrichment(self) -> None:
        item_200 = next(x for x in self.index.items if x["seq"] == "200")
        self.assertEqual(item_200["l2"], "农林水利设施")
        self.assertEqual(item_200["l3"], "河道标志、警示牌")

        landscape_light = next(x for x in self.index.items if x["seq"] == "61")
        self.assertIn("景观照明", landscape_light["keywords"])
        self.assertIn("路灯归", landscape_light["note"])

    def test_colloquial_queries(self) -> None:
        cases = [
            ("楼道电瓶车飞线充电", {"电动车违规充电", "电瓶车楼道内违规停放"}, 3),
            ("标有中国移动的井盖破损", {"通讯(网络)井盖"}, 1),
            ("楼下烧烤店半夜油烟大还吵", {"餐饮油烟污染", "油烟污染", "商业噪音"}, 6),
            ("老板拖欠工人薪资", {"欠薪纠纷"}, 1),
            ("高龄独居老人多日未出门求助", {"家庭异动求助类"}, 1),
            ("小区景观灯不亮了", {"景观灯"}, 1),
            ("325", {"电动车违规充电"}, 1),
        ]
        for query, expected_labels, top_k in cases:
            hits = search_items(self.index, query, limit=10)
            top_labels = {h["l3"] or h["l2"] or h["l1_name"] for h in hits[:top_k]}
            self.assertTrue(
                top_labels & expected_labels,
                f"Query {query!r} top-{top_k} {top_labels} missed {expected_labels}",
            )

    def test_sector_and_l1_filters(self) -> None:
        hits = search_items(self.index, "", sector="平安法治", l1_code="18", limit=50)
        self.assertEqual(len(hits), 15)
        self.assertTrue(all(h["l1_code"] == "18" for h in hits))

    def test_search_match_score_descending(self) -> None:
        hits = search_items(self.index, "井盖破损", limit=5)
        self.assertGreaterEqual(len(hits), 3)
        scores = [h["match_score"] for h in hits]
        self.assertTrue(all(0 <= s <= 100 for s in scores))
        self.assertEqual(scores, sorted(scores, reverse=True))


class LLMAndVisionClassifierTests(unittest.TestCase):
    """Verify text rerank, two-stage vision classification, validation, and fallbacks."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.index = SearchIndex.from_file(CATALOG_PATH)

    def test_local_mode_when_key_missing(self) -> None:
        cfg = LLMConfig(api_key="", base_url="https://api.deepseek.com/v1", model="deepseek-chat")
        res = classify_event(self.index, "楼道电瓶车飞线充电", use_llm=True, config=cfg)
        self.assertEqual(res["mode"], "local")
        self.assertFalse(res["llm_enabled"])
        self.assertEqual(len(res["top_choices"]), 3)
        self.assertEqual([c["rank"] for c in res["top_choices"]], [1, 2, 3])
        self.assertIn("网格巡查发现", res["optimized_description"])

    def test_llm_rerank_filters_hallucinated_ids_and_pads_top3(self) -> None:
        cfg = LLMConfig(api_key="test-key", base_url="https://api.deepseek.com/v1", model="deepseek-flash")
        target = next(x for x in self.index.items if x["seq"] == "325")

        def fake_transport(_cfg, _messages) -> str:
            return json.dumps(
                {
                    "summary": "涉及电动车飞线违规充电消防隐患",
                    "optimized_description": "网格巡查发现：某小区楼道内存在居民拉设飞线为电动车充电的情况，存在较大火灾隐患。网格员已现场拍照留痕并先行劝导，现上报平台请相关物业及消防部门协同处置。",
                    "matches": [
                        {"id": "non-existent-id", "score": 99, "confidence": "高", "reason": "幻觉"},
                        {"id": target["id"], "score": 96, "confidence": "高", "reason": "飞线充电属于电动车违规充电"},
                    ],
                },
                ensure_ascii=False,
            )

        res = classify_event(
            self.index,
            "小区一楼拉飞线给电动车充电",
            use_llm=True,
            config=cfg,
            transport=fake_transport,
        )
        self.assertEqual(res["mode"], "llm")
        self.assertEqual(res["results"][0]["id"], target["id"])
        self.assertEqual(res["top_choices"][0]["match_score"], 96)
        self.assertEqual(len(res["top_choices"]), 3)
        self.assertEqual([c["rank"] for c in res["top_choices"]], [1, 2, 3])
        self.assertIn("网格巡查发现", res["optimized_description"])
        self.assertNotIn("non-existent-id", [r["id"] for r in res["results"]])

    def test_selected_id_overrides_top_choice(self) -> None:
        cfg = LLMConfig(api_key="test-key", base_url="https://api.deepseek.com/v1", model="deepseek-flash")
        chosen = next(x for x in self.index.items if x["seq"] == "324")

        def fake_transport(_cfg, messages) -> str:
            self.assertIn(chosen["id"], messages[0]["content"])
            return json.dumps(
                {
                    "summary": "已按楼道停放类别重拟描述",
                    "optimized_description": "网格巡查发现：某小区单元楼道内存在电瓶车违规停放占用疏散通道问题，已现场劝导并拍照留痕。",
                    "matches": [{"id": chosen["id"], "score": 98, "confidence": "高", "reason": "用户选定"}],
                },
                ensure_ascii=False,
            )

        res = classify_event(
            self.index,
            "楼道停着电瓶车还拉线",
            use_llm=True,
            selected_id=chosen["id"],
            config=cfg,
            transport=fake_transport,
        )
        self.assertEqual(res["top_choices"][0]["id"], chosen["id"])
        self.assertIn("电瓶车违规停放", res["optimized_description"])

    def test_llm_network_error_falls_back_cleanly(self) -> None:
        cfg = LLMConfig(api_key="test-key", base_url="https://api.deepseek.com/v1", model="deepseek-chat")

        def broken_transport(_cfg, _messages) -> str:
            raise urllib.error.URLError("offline")

        res = classify_event(
            self.index,
            "标有中国移动的井盖破损",
            use_llm=True,
            config=cfg,
            transport=broken_transport,
        )
        self.assertEqual(res["mode"], "local_fallback")
        self.assertEqual(res["results"][0]["l2"], "通讯(网络)井盖")

    def test_optimize_event_description_llm_and_fallback(self) -> None:
        cfg = LLMConfig(api_key="test-key", base_url="https://api.deepseek.com/v1", model="deepseek-flash")
        chosen = next(x for x in self.index.items if "乱堆物" in x["l2"])

        def fake_transport(used_cfg, messages) -> str:
            self.assertEqual(used_cfg.model, "deepseek-flash")
            self.assertIn(chosen["path"], messages[0]["content"])
            return json.dumps(
                {
                    "summary": "已按标准网格规范润色完成",
                    "optimized_description": "【请补充具体小区/楼栋点位】网格巡查发现楼道堆放纸箱杂物，已劝导清理并拍照留痕。",
                },
                ensure_ascii=False,
            )

        res = optimize_event_description(
            self.index,
            "楼道堆了一堆纸箱子",
            selected_id=chosen["id"],
            use_llm=True,
            config=cfg,
            transport=fake_transport,
        )
        self.assertEqual(res["mode"], "llm")
        self.assertEqual(res["model"], "deepseek-flash")
        self.assertIn("网格巡查发现", res["optimized_description"])

        empty_res = optimize_event_description(self.index, "   ", config=cfg)
        self.assertEqual(empty_res["optimized_description"], "")

        def broken_transport(_cfg, _messages) -> str:
            raise urllib.error.URLError("timeout")

        fb = optimize_event_description(
            self.index,
            "海曙某小区井盖松动",
            use_llm=True,
            config=cfg,
            transport=broken_transport,
        )
        self.assertEqual(fb["mode"], "local_fallback")
        self.assertIn("海曙某小区井盖松动", fb["optimized_description"])

    def test_reoptimize_with_custom_instruction_and_model_override(self) -> None:
        base_cfg = LLMConfig(api_key="", base_url="", model="")
        custom = LLMConfig.from_override(
            base_cfg,
            {"api_key": "sk-custom", "base_url": "https://api.openai.com/v1/", "model": "gpt-4o-mini"},
        )
        self.assertTrue(custom.enabled)
        self.assertEqual(custom.base_url, "https://api.openai.com/v1")
        self.assertEqual(custom.model, "gpt-4o-mini")

        with self.assertRaises(ValueError):
            LLMConfig.from_override(base_cfg, {"api_key": "sk-1", "base_url": "file:///etc/passwd"})

        ping_ok = test_model_connection(
            custom,
            role="text",
            transport=lambda c, msgs: '{"ok": true}',
        )
        self.assertTrue(ping_ok["ok"])

        def reopt_transport(used_cfg, messages) -> str:
            self.assertEqual(used_cfg.api_key, "sk-custom")
            self.assertIn("精简到60字内", messages[1]["content"])
            return json.dumps(
                {
                    "summary": "已按精简要求完成再优化",
                    "optimized_description": "某小区东门盲道被共享单车占用，已拍照劝导，请协调清运。",
                },
                ensure_ascii=False,
            )

        reopt = optimize_event_description(
            self.index,
            query="某小区东门共享单车占盲道",
            current_text="较长的旧版本描述文本",
            instruction="精简到60字内",
            config=custom,
            transport=reopt_transport,
        )
        self.assertEqual(reopt["mode"], "llm")
        self.assertIn("盲道被共享单车占用", reopt["optimized_description"])

    def test_image_data_url_validation(self) -> None:
        normalized = validate_image_data_url(SAMPLE_DATA_URL)
        self.assertTrue(normalized.startswith("data:image/png;base64,"))

        with self.assertRaises(ValueError):
            validate_image_data_url("https://example.com/test.png")

        with self.assertRaises(ValueError):
            validate_image_data_url("data:image/png;base64,not-valid-base64!!!")

        huge_b64 = base64.b64encode(b"x" * (4 * 1024 * 1024 + 10)).decode("ascii")
        with self.assertRaises(ValueError):
            validate_image_data_url(f"data:image/jpeg;base64,{huge_b64}")

    def test_vision_from_env_skips_text_only_models(self) -> None:
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-ds"}, clear=True):
            v = LLMConfig.vision_from_env()
            self.assertTrue(v.enabled)
            self.assertEqual(v.model, "deepseek-flash")

        with patch.dict(
            os.environ,
            {"DEEPSEEK_API_KEY": "sk-ds", "LLM_MODEL": "deepseek-v4-pro"},
            clear=True,
        ):
            v = LLMConfig.vision_from_env()
            self.assertFalse(v.enabled)

        with patch.dict(
            os.environ,
            {"LLM_API_KEY": "sk-mm", "LLM_BASE_URL": "https://api.openai.com/v1", "LLM_MODEL": "gpt-4o-mini"},
            clear=True,
        ):
            v = LLMConfig.vision_from_env()
            self.assertTrue(v.enabled)
            self.assertEqual(v.model, "gpt-4o-mini")

        with patch.dict(
            os.environ,
            {
                "DEEPSEEK_API_KEY": "sk-ds",
                "LLM_MODEL": "deepseek-v4-pro",
                "VISION_API_KEY": "sk-qwen",
                "VISION_BASE_URL": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                "VISION_MODEL": "qwen-vl-max",
            },
            clear=True,
        ):
            v = LLMConfig.vision_from_env()
            self.assertTrue(v.enabled)
            self.assertEqual(v.model, "qwen-vl-max")

    def test_image_classification_without_vision_key(self) -> None:
        empty_cfg = LLMConfig(api_key="", base_url="", model="")
        res = classify_event(
            self.index,
            query="楼道电瓶车",
            image_data_url=SAMPLE_DATA_URL,
            use_llm=True,
            config=empty_cfg,
            vision_config=empty_cfg,
        )
        self.assertEqual(res["mode"], "local_no_vision")
        self.assertFalse(res["vision_enabled"])
        self.assertGreater(len(res["results"]), 0)

    def test_image_two_stage_vision_classification(self) -> None:
        v_cfg = LLMConfig(api_key="sk-vision", base_url="https://api.openai.com/v1", model="gpt-4o-mini")
        text_cfg = LLMConfig(api_key="", base_url="", model="")
        target = next(x for x in self.index.items if x["seq"] == "40")
        calls = []

        def fake_transport(cfg, messages) -> str:
            calls.append((cfg.model, messages))
            if len(calls) == 1:
                # Stage 1: Vision extracts scene description & keywords
                return json.dumps(
                    {
                        "scene_description": "人行道上一个印有中国移动字样的井盖破损下沉",
                        "keywords": ["中国移动", "井盖", "破损"],
                        "l1_codes": ["09"],
                    },
                    ensure_ascii=False,
                )
            # Stage 2: Grounded rerank picks exact ID
            return json.dumps(
                {
                    "summary": "图片中可见标有“中国移动”字样的通讯井盖破损，应归入通讯(网络)井盖。",
                    "matches": [
                        {"id": target["id"], "confidence": "高", "reason": "井盖表面有中国移动字样且破损"}
                    ],
                },
                ensure_ascii=False,
            )

        res = classify_event(
            self.index,
            query="",
            image_data_url=SAMPLE_DATA_URL,
            use_llm=True,
            config=text_cfg,
            vision_config=v_cfg,
            transport=fake_transport,
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(res["mode"], "vision_llm")
        self.assertEqual(res["results"][0]["id"], target["id"])
        self.assertEqual(res["results"][0]["l2"], "通讯(网络)井盖")
        self.assertIn("中国移动", res["image_analysis"]["keywords"])


class CatalogUploadParserTests(unittest.TestCase):
    """Verify CSV, Markdown, JSON, XLSX, DOCX upload parsing and merge/replace semantics."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.base_catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))

    def test_csv_gbk_merge_and_md_replace(self) -> None:
        csv_text = (
            "板块,一级代码,一级标签,二级标签,三级标签,备注,关键词\n"
            "平安法治,18,消防安全,新能源隐患,便携储能起火冒烟,小区架空层或户内储能电源异常冒烟,储能、起火、冒烟\n"
        )
        merged, stats = apply_catalog_upload(
            self.base_catalog, "extra.csv", csv_text.encode("gb18030"), mode="merge"
        )
        self.assertEqual(stats["added"], 1)
        self.assertEqual(merged["total_items"], 415)
        self.assertTrue(any(i["l3"] == "便携储能起火冒烟" for i in merged["items"]))

        md_text = (
            "## 社区专项治理\n"
            "### 31 智慧微改造\n"
            "- 无障碍坡道加装：老旧单元门口加装轮椅坡道诉求\n"
        )
        replaced, r_stats = apply_catalog_upload(
            self.base_catalog, "custom.md", md_text.encode("utf-8"), mode="replace"
        )
        self.assertEqual(r_stats["mode"], "replace")
        self.assertEqual(replaced["total_items"], 1)
        self.assertEqual(replaced["items"][0]["l2"], "无障碍坡道加装")

    def test_xlsx_and_docx_native_parsing(self) -> None:
        xlsx_buf = io.BytesIO()
        with zipfile.ZipFile(xlsx_buf, "w") as zf:
            zf.writestr(
                "xl/sharedStrings.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                "<si><t>板块</t></si><si><t>一级标签</t></si><si><t>二级标签</t></si><si><t>备注</t></si>"
                "<si><t>公共服务</t></si><si><t>30 社区服务</t></si><si><t>高空抛物监测</t></si><si><t>加装摄像头建议</t></si>"
                "</sst>",
            )
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                "<sheetData>"
                '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>3</v></c></row>'
                '<row r="2"><c r="A2" t="s"><v>4</v></c><c r="B2" t="s"><v>5</v></c><c r="C2" t="s"><v>6</v></c><c r="D2" t="s"><v>7</v></c></row>'
                "</sheetData></worksheet>",
            )
        xlsx_cat, xlsx_stats = apply_catalog_upload(
            self.base_catalog, "events.xlsx", xlsx_buf.getvalue(), mode="merge"
        )
        self.assertEqual(xlsx_stats["added"], 1)
        self.assertTrue(any(i["l2"] == "高空抛物监测" for i in xlsx_cat["items"]))

        docx_buf = io.BytesIO()
        with zipfile.ZipFile(docx_buf, "w") as zf:
            zf.writestr(
                "word/document.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body><w:tbl>"
                "<w:tr><w:tc><w:p><w:r><w:t>二级标签</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>说明</w:t></w:r></w:p></w:tc></w:tr>"
                "<w:tr><w:tc><w:p><w:r><w:t>低空无人机扰民</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>社区夜间违规飞行</w:t></w:r></w:p></w:tc></w:tr>"
                "</w:tbl></w:body></w:document>",
            )
        docx_cat, docx_stats = apply_catalog_upload(
            self.base_catalog, "events.docx", docx_buf.getvalue(), mode="merge"
        )
        self.assertEqual(docx_stats["added"], 1)
        self.assertTrue(any(i["l2"] == "低空无人机扰民" for i in docx_cat["items"]))

        with self.assertRaises(ValueError):
            apply_catalog_upload(self.base_catalog, "bad.exe", b"123", mode="merge")

    def test_pdf_parsing_tables_text_and_llm_fallback(self) -> None:
        # Build a genuine single-page minimal PDF byte stream
        stream_data = b"BT /F1 12 Tf 72 720 Td (SolarHazard : Loose rooftop panel) Tj ET"
        objs = [
            b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
            b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
            (
                b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
            ),
            (
                f"4 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
                + stream_data
                + b"\nendstream\nendobj\n"
            ),
            b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        ]
        pdf_buf = bytearray(b"%PDF-1.4\n")
        offsets = [0]
        for obj in objs:
            offsets.append(len(pdf_buf))
            pdf_buf.extend(obj)
        xref_pos = len(pdf_buf)
        pdf_buf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
        for off in offsets[1:]:
            pdf_buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
        pdf_buf.extend(
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
        )
        real_pdf_cat, real_stats = apply_catalog_upload(
            self.base_catalog, "real.pdf", bytes(pdf_buf), mode="replace"
        )
        self.assertEqual(real_stats["added"], 1)
        self.assertIn("SolarHazard", real_pdf_cat["items"][0]["l2"])

        # Multi-page PDF table carrying header + heading context across pages
        fake_tables = [
            {
                "sector": "经济生态",
                "l1_code": "09",
                "l1_name": "城市管理",
                "rows": [
                    ["序号", "二级标签", "备注"],
                    ["1", "智慧灯杆故障", "多杆合一灯杆显示屏或供电异常"],
                ],
            },
            {
                "sector": "经济生态",
                "l1_code": "09",
                "l1_name": "城市管理",
                "rows": [
                    ["2", "智能垃圾厢房满溢", "分类厢房满溢异味或门禁故障"],
                ],
            },
        ]
        with patch("app.catalog_manager._extract_pdf_content", return_value=(fake_tables, "")):
            pdf_cat, pdf_stats = apply_catalog_upload(
                self.base_catalog, "directory.pdf", b"%PDF-mock", mode="merge"
            )
            self.assertEqual(pdf_stats["added"], 2)
            self.assertTrue(any(i["l2"] == "智能垃圾厢房满溢" for i in pdf_cat["items"]))

        # Scanned PDF without selectable text yields explicit actionable error
        with patch("app.catalog_manager._extract_pdf_content", return_value=([], "   ")):
            with self.assertRaises(ValueError) as ctx:
                apply_catalog_upload(self.base_catalog, "scan.pdf", b"%PDF-scan", mode="merge")
            self.assertIn("扫描版 PDF", str(ctx.exception))

        # Narrative PDF falls back to LLM structuring when text model config is provided
        cfg = LLMConfig(api_key="sk-pdf", base_url="https://api.deepseek.com/v1", model="deepseek-flash")
        narrative = "本次专项行动新增社区微更新类排查事项，重点关注老旧车棚充电插座老化风险与楼道应急灯缺失。"
        with patch("app.catalog_manager._extract_pdf_content", return_value=([], narrative)):
            nar_cat, nar_stats = apply_catalog_upload(
                self.base_catalog,
                "notice.pdf",
                b"%PDF-narrative",
                mode="merge",
                llm_config=cfg,
                transport=lambda _c, _m: json.dumps(
                    {
                        "items": [
                            {
                                "sector": "平安法治",
                                "l1_code": "18",
                                "l1_name": "消防安全",
                                "l2": "车棚插座老化",
                                "l3": "",
                                "note": "集中充电插座老化破损隐患",
                                "keywords": ["车棚", "插座"],
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
            )
            self.assertEqual(nar_stats["added"], 1)
            self.assertTrue(any(i["l2"] == "车棚插座老化" for i in nar_cat["items"]))


class HTTPServerTests(unittest.TestCase):
    """End-to-end HTTP endpoint integration checks."""

    @classmethod
    def setUpClass(cls) -> None:
        os.environ["QUIET_LOGS"] = "1"
        for k in ("LLM_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY", "VISION_API_KEY", "VISION_MODEL"):
            os.environ.pop(k, None)
        cls.temp_dir = tempfile.TemporaryDirectory()
        cls.temp_catalog_path = Path(cls.temp_dir.name) / "catalog.json"
        shutil.copy2(CATALOG_PATH, cls.temp_catalog_path)
        cls.server = create_server(
            host="127.0.0.1",
            port=0,
            catalog_path=cls.temp_catalog_path,
            users_path=Path(cls.temp_dir.name) / "no_users.json",
        )
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.temp_dir.cleanup()

    def test_static_and_api_routes(self) -> None:
        base = f"http://127.0.0.1:{self.port}"
        with urllib.request.urlopen(f"{base}/") as r:
            self.assertEqual(r.status, 200)
            html = r.read().decode("utf-8")
            self.assertIn("基层智治报事件优化助手", html)
            self.assertNotIn("宁波", html)
            self.assertIn("社会治理事件类型与上报助手", html)
            self.assertIn("<title>社会治理事件类型与上报助手</title>", html)
            self.assertIn("检索优化", html)
            self.assertIn("再优化", html)
            self.assertIn("模型配置", html)
            self.assertIn("更新知识库", html)
            self.assertIn("全部板块 · 事件分类学习库", html)
            self.assertGreater(html.index("id=\"librarySection\""), html.index("id=\"queryResultsBox\""))
            self.assertIn("历史优化记录", html)
            self.assertIn(".pdf", html)
            self.assertNotIn('id="optimizeBtn"', html)
            self.assertIn('id="copyReportBtn"', html)
            self.assertIn("上传图片", html)
            self.assertIn("浙ICP备2026112362号", html)
            self.assertIn("https://beian.miit.gov.cn/", html)
            self.assertIn("no-store", r.headers.get("Cache-Control", ""))

        for asset in ("/static/styles.css", "/static/app.js"):
            with urllib.request.urlopen(f"{base}{asset}") as r:
                self.assertEqual(r.status, 200)
                self.assertIn("no-store", r.headers.get("Cache-Control", ""))

        with urllib.request.urlopen(f"{base}/api/health") as r:
            health = json.loads(r.read().decode("utf-8"))
            self.assertEqual(health["status"], "ok")
            self.assertEqual(health["catalog_source"], "2024年事件类型库")
            self.assertNotIn("宁波", health["catalog_source"])
            self.assertEqual(health["total_items"], 414)
            self.assertEqual(health["l1_count"], 30)
            self.assertIn("vision_enabled", health)

        q = urllib.parse.quote("井盖")
        with urllib.request.urlopen(f"{base}/api/search?q={q}&limit=5") as r:
            search_res = json.loads(r.read().decode("utf-8"))
            self.assertEqual(search_res["count"], 5)

        req = urllib.request.Request(
            f"{base}/api/classify",
            data=json.dumps({"query": "老板拖欠工人薪资"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as r:
            classify_res = json.loads(r.read().decode("utf-8"))
            self.assertEqual(classify_res["mode"], "local")
            self.assertEqual(classify_res["results"][0]["l3"], "欠薪纠纷")
            self.assertEqual(len(classify_res["top_choices"]), 3)
            self.assertTrue(classify_res["optimized_description"])

        img_req = urllib.request.Request(
            f"{base}/api/classify",
            data=json.dumps({"query": "井盖", "image_data_url": SAMPLE_DATA_URL}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(img_req) as r:
            img_res = json.loads(r.read().decode("utf-8"))
            self.assertEqual(img_res["mode"], "local_no_vision")
            self.assertGreater(len(img_res["results"]), 0)

        opt_req = urllib.request.Request(
            f"{base}/api/optimize",
            data=json.dumps(
                {
                    "query": "江北某小区路灯坏了",
                    "current_text": "原始优化文稿",
                    "instruction": "突出夜间安全隐患",
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(opt_req) as r:
            opt_res = json.loads(r.read().decode("utf-8"))
            self.assertEqual(opt_res["mode"], "local")
            self.assertIn("突出夜间安全隐患", opt_res["optimized_description"])

        test_req = urllib.request.Request(
            f"{base}/api/model-test",
            data=json.dumps({"role": "text", "config": {"api_key": ""}}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(test_req) as r:
            test_res = json.loads(r.read().decode("utf-8"))
            self.assertFalse(test_res["ok"])

        csv_b64 = base64.b64encode(
            "板块,一级代码,一级标签,二级标签,备注\n公共服务,30,社区服务,充电车棚扩建,老旧小区增设集中充电车棚需求\n".encode(
                "utf-8"
            )
        ).decode("ascii")
        up_req = urllib.request.Request(
            f"{base}/api/catalog/upload",
            data=json.dumps({"filename": "append.csv", "content_base64": csv_b64, "mode": "merge"}).encode(
                "utf-8"
            ),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(up_req) as r:
            up_res = json.loads(r.read().decode("utf-8"))
            self.assertEqual(up_res["total_items"], 415)

        q2 = urllib.parse.quote("充电车棚扩建")
        with urllib.request.urlopen(f"{base}/api/search?q={q2}&limit=5") as r:
            s2 = json.loads(r.read().decode("utf-8"))
            self.assertEqual(s2["results"][0]["l2"], "充电车棚扩建")

        reset_req = urllib.request.Request(
            f"{base}/api/catalog/reset",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(reset_req) as r:
            reset_res = json.loads(r.read().decode("utf-8"))
            self.assertEqual(reset_res["total_items"], 414)

    def test_invalid_image_returns_400(self) -> None:
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/classify",
            data=json.dumps({"image_data_url": "not-an-image"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 400)

    def test_static_path_traversal_blocked(self) -> None:
        url = f"http://127.0.0.1:{self.port}/static/../app/server.py"
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(url)
        self.assertIn(ctx.exception.code, (403, 404))


class AuthAndRBACTests(unittest.TestCase):
    """Authentication, session cookie, rate limit, and RBAC permission tests."""

    def test_password_hash_and_auth_manager_rate_limit(self) -> None:
        encoded = hash_password("StrongPass!1")
        self.assertTrue(verify_password("StrongPass!1", encoded))
        self.assertFalse(verify_password("WrongPass", encoded))

        with tempfile.TemporaryDirectory() as td:
            users_path = Path(td) / "users.json"
            secret_path = Path(td) / ".auth_secret"
            manager = AuthManager.from_paths(users_path, secret_path)
            self.assertFalse(manager.enabled)
            manager.set_user("admin_u", "admin", "Admin@123", "测试管理员")
            manager.set_user("grid_u", "grid", "Grid@123", "测试网格员")
            self.assertTrue(manager.enabled)

            token = manager.create_session_token(manager.authenticate("admin_u", "Admin@123", client_ip="10.0.0.1"))
            self.assertIsNotNone(manager.verify_session_token(token))
            self.assertIsNone(manager.verify_session_token(token + "tamper"))

            for _ in range(10):
                self.assertIsNone(manager.authenticate("grid_u", "bad-pw", client_ip="10.0.0.2"))
            with self.assertRaises(PermissionError):
                manager.authenticate("grid_u", "Grid@123", client_ip="10.0.0.2")
            self.assertIsNotNone(manager.authenticate("grid_u", "Grid@123", client_ip="10.0.0.3"))

    def test_http_auth_rbac_and_password_change(self) -> None:
        os.environ["QUIET_LOGS"] = "1"
        for k in ("LLM_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY", "VISION_API_KEY", "VISION_MODEL"):
            os.environ.pop(k, None)

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            temp_catalog_path = td_path / "catalog.json"
            users_path = td_path / "users.json"
            shutil.copy2(CATALOG_PATH, temp_catalog_path)

            manager = AuthManager.from_paths(users_path, td_path / ".auth_secret")
            manager.set_user("admin1", "admin", "AdminPass99!", "管理员一号")
            manager.set_user("grid1", "grid", "GridPass88!", "网格员一号")

            server = create_server(
                host="127.0.0.1",
                port=0,
                catalog_path=temp_catalog_path,
                users_path=users_path,
            )
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{port}"

            def make_opener() -> urllib.request.OpenerDirector:
                cj = http.cookiejar.CookieJar()
                return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

            def req_json(
                opener: urllib.request.OpenerDirector,
                path: str,
                payload: dict | None = None,
                method: str | None = None,
            ) -> tuple[int, dict]:
                data = None if payload is None else json.dumps(payload).encode("utf-8")
                headers = {"Content-Type": "application/json"} if data is not None else {}
                req = urllib.request.Request(
                    f"{base}{path}",
                    data=data,
                    headers=headers,
                    method=method or ("POST" if data is not None else "GET"),
                )
                try:
                    with opener.open(req) as resp:
                        return resp.status, json.loads(resp.read().decode("utf-8"))
                except urllib.error.HTTPError as err:
                    return err.code, json.loads(err.read().decode("utf-8"))

            try:
                anon = make_opener()
                with anon.open(f"{base}/") as resp:
                    html = resp.read().decode("utf-8")
                    self.assertIn("loginGate", html)

                status, health = req_json(anon, "/api/health")
                self.assertEqual(status, 200)
                self.assertTrue(health["auth_required"])
                self.assertFalse(health["authenticated"])
                self.assertNotIn("total_items", health)
                self.assertNotIn("llm_enabled", health)

                for path, payload in (
                    ("/api/catalog", None),
                    (f"/api/search?q={urllib.parse.quote('路灯')}", None),
                    ("/api/classify", {"query": "欠薪"}),
                    ("/api/catalog/upload", {"filename": "x.csv", "content_base64": ""}),
                ):
                    code, body = req_json(anon, path, payload)
                    self.assertEqual(code, 401, path)
                    self.assertEqual(body.get("code"), "AUTH_REQUIRED")

                grid = make_opener()
                code, bad = req_json(grid, "/api/auth/login", {"username": "grid1", "password": "wrong"})
                self.assertEqual(code, 401)
                self.assertIn("error", bad)

                code, login_res = req_json(
                    grid,
                    "/api/auth/login",
                    {"username": "grid1", "password": "GridPass88!"},
                )
                self.assertEqual(code, 200)
                self.assertEqual(login_res["user"]["role"], "grid")

                code, grid_health = req_json(grid, "/api/health")
                self.assertEqual(code, 200)
                self.assertTrue(grid_health["authenticated"])
                self.assertGreaterEqual(grid_health["total_items"], 414)

                code, search_res = req_json(grid, f"/api/search?q={urllib.parse.quote('欠薪')}&limit=5")
                self.assertEqual(code, 200)
                self.assertGreater(len(search_res["results"]), 0)

                code, cls_res = req_json(grid, "/api/classify", {"query": "老板拖欠工人薪资"})
                self.assertEqual(code, 200)
                self.assertTrue(cls_res["optimized_description"])

                csv_b64 = base64.b64encode(
                    "板块,一级代码,一级标签,二级标签,备注\n公共服务,30,社区服务,测试扩建,备注\n".encode("utf-8")
                ).decode("ascii")
                code, up_err = req_json(
                    grid,
                    "/api/catalog/upload",
                    {"filename": "append.csv", "content_base64": csv_b64, "mode": "merge"},
                )
                self.assertEqual(code, 403)
                self.assertEqual(up_err.get("code"), "FORBIDDEN")

                code, reset_err = req_json(grid, "/api/catalog/reset", {})
                self.assertEqual(code, 403)

                admin = make_opener()
                code, admin_login = req_json(
                    admin,
                    "/api/auth/login",
                    {"username": "admin1", "password": "AdminPass99!"},
                )
                self.assertEqual(code, 200)
                self.assertEqual(admin_login["user"]["role"], "admin")

                code, up_ok = req_json(
                    admin,
                    "/api/catalog/upload",
                    {"filename": "append.csv", "content_base64": csv_b64, "mode": "merge"},
                )
                self.assertEqual(code, 200)
                self.assertEqual(up_ok["total_items"], 415)

                code, reset_ok = req_json(admin, "/api/catalog/reset", {})
                self.assertEqual(code, 200)
                self.assertEqual(reset_ok["total_items"], 414)

                code, _ = req_json(
                    grid,
                    "/api/auth/change-password",
                    {"old_password": "wrong", "new_password": "NewGridPass77!"},
                )
                self.assertEqual(code, 403)

                code, _ = req_json(
                    grid,
                    "/api/auth/change-password",
                    {"old_password": "GridPass88!", "new_password": "123"},
                )
                self.assertEqual(code, 400)

                code, chg_ok = req_json(
                    grid,
                    "/api/auth/change-password",
                    {"old_password": "GridPass88!", "new_password": "NewGridPass77!"},
                )
                self.assertEqual(code, 200)

                code, _ = req_json(grid, "/api/auth/logout", {})
                self.assertEqual(code, 200)
                code, _ = req_json(grid, f"/api/search?q={urllib.parse.quote('欠薪')}", None)
                self.assertEqual(code, 401)

                grid_new = make_opener()
                code, _ = req_json(
                    grid_new,
                    "/api/auth/login",
                    {"username": "grid1", "password": "GridPass88!"},
                )
                self.assertEqual(code, 401)
                code, _ = req_json(
                    grid_new,
                    "/api/auth/login",
                    {"username": "grid1", "password": "NewGridPass77!"},
                )
                self.assertEqual(code, 200)
            finally:
                server.shutdown()
                server.server_close()

    def test_admin_user_management_endpoints_and_guards(self) -> None:
        os.environ["QUIET_LOGS"] = "1"
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            temp_catalog_path = td_path / "catalog.json"
            users_path = td_path / "users.json"
            shutil.copy2(CATALOG_PATH, temp_catalog_path)

            manager = AuthManager.from_paths(users_path, td_path / ".auth_secret")
            manager.set_user("admin1", "admin", "AdminPass99!", "主管理员")
            manager.set_user("grid1", "grid", "GridPass88!", "一网格")

            server = create_server(
                host="127.0.0.1",
                port=0,
                catalog_path=temp_catalog_path,
                users_path=users_path,
            )
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{port}"

            def make_opener() -> urllib.request.OpenerDirector:
                cj = http.cookiejar.CookieJar()
                return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

            def req_json(
                opener: urllib.request.OpenerDirector,
                path: str,
                payload: dict | None = None,
            ) -> tuple[int, dict]:
                data = None if payload is None else json.dumps(payload).encode("utf-8")
                headers = {"Content-Type": "application/json"} if data is not None else {}
                req = urllib.request.Request(
                    f"{base}{path}",
                    data=data,
                    headers=headers,
                    method="POST" if data is not None else "GET",
                )
                try:
                    with opener.open(req) as resp:
                        return resp.status, json.loads(resp.read().decode("utf-8"))
                except urllib.error.HTTPError as err:
                    return err.code, json.loads(err.read().decode("utf-8"))

            try:
                anon = make_opener()
                with anon.open(f"{base}/") as r:
                    html = r.read().decode("utf-8")
                    self.assertIn("usersPanel", html)
                    self.assertIn("toggleUsersBtn", html)

                code, _ = req_json(anon, "/api/auth/users", None)
                self.assertEqual(code, 401)
                code, _ = req_json(anon, "/api/auth/users", {"username": "grid2", "role": "grid", "password": "Grid2Pass!"})
                self.assertEqual(code, 401)

                grid = make_opener()
                code, _ = req_json(grid, "/api/auth/login", {"username": "grid1", "password": "GridPass88!"})
                self.assertEqual(code, 200)
                for p, pl in (
                    ("/api/auth/users", None),
                    ("/api/auth/users", {"username": "grid2", "role": "grid", "password": "Grid2Pass!"}),
                    ("/api/auth/users/reset-password", {"username": "grid1", "new_password": "ResetPass1!"}),
                    ("/api/auth/users/delete", {"username": "grid1"}),
                ):
                    code, body = req_json(grid, p, pl)
                    self.assertEqual(code, 403, p)
                    self.assertEqual(body.get("code"), "FORBIDDEN")

                admin = make_opener()
                code, _ = req_json(admin, "/api/auth/login", {"username": "admin1", "password": "AdminPass99!"})
                self.assertEqual(code, 200)

                code, listed = req_json(admin, "/api/auth/users", None)
                self.assertEqual(code, 200)
                self.assertEqual([u["username"] for u in listed["users"]], ["admin1", "grid1"])
                for u in listed["users"]:
                    self.assertNotIn("password_hash", u)

                # Validation checks
                code, _ = req_json(admin, "/api/auth/users", {"username": "bad name!", "role": "grid", "password": "Valid123!"})
                self.assertEqual(code, 400)
                code, _ = req_json(admin, "/api/auth/users", {"username": "grid2", "role": "grid", "password": "123"})
                self.assertEqual(code, 400)
                code, _ = req_json(admin, "/api/auth/users", {"username": "grid1", "role": "grid", "password": "Valid123!"})
                self.assertEqual(code, 409)

                # Create new grid account and verify login + RBAC
                code, created = req_json(
                    admin,
                    "/api/auth/users",
                    {"username": "grid2", "role": "grid", "password": "Grid2Init!", "display_name": "二网格员"},
                )
                self.assertEqual(code, 201)
                self.assertEqual(created["user"]["username"], "grid2")

                grid2 = make_opener()
                code, _ = req_json(grid2, "/api/auth/login", {"username": "grid2", "password": "Grid2Init!"})
                self.assertEqual(code, 200)
                code, _ = req_json(grid2, f"/api/search?q={urllib.parse.quote('井盖')}&limit=3", None)
                self.assertEqual(code, 200)
                code, _ = req_json(grid2, "/api/catalog/reset", {})
                self.assertEqual(code, 403)

                # Admin resets grid2 password -> new login works
                code, _ = req_json(
                    admin,
                    "/api/auth/users/reset-password",
                    {"username": "grid2", "new_password": "Grid2Reset!"},
                )
                self.assertEqual(code, 200)
                grid2_b = make_opener()
                code, _ = req_json(grid2_b, "/api/auth/login", {"username": "grid2", "password": "Grid2Init!"})
                self.assertEqual(code, 401)
                code, _ = req_json(grid2_b, "/api/auth/login", {"username": "grid2", "password": "Grid2Reset!"})
                self.assertEqual(code, 200)

                # Self-delete guard & last-admin guard (cannot delete admin1 while logged in or as last admin)
                code, _ = req_json(admin, "/api/auth/users/delete", {"username": "admin1"})
                self.assertEqual(code, 400)

                # Delete grid2 -> active session cookie stops working
                code, _ = req_json(admin, "/api/auth/users/delete", {"username": "grid2"})
                self.assertEqual(code, 200)
                code, _ = req_json(grid2_b, f"/api/search?q={urllib.parse.quote('井盖')}&limit=3", None)
                self.assertEqual(code, 401)
            finally:
                server.shutdown()
                server.server_close()

    def test_bearer_token_and_app_cors_origins(self) -> None:
        os.environ["QUIET_LOGS"] = "1"
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            temp_catalog_path = td_path / "catalog.json"
            users_path = td_path / "users.json"
            shutil.copy2(CATALOG_PATH, temp_catalog_path)

            manager = AuthManager.from_paths(users_path, td_path / ".auth_secret")
            manager.set_user("admin1", "admin", "AdminPass99!", "管理员")
            manager.set_user("grid1", "grid", "GridPass88!", "网格员")

            server = create_server(
                host="127.0.0.1",
                port=0,
                catalog_path=temp_catalog_path,
                users_path=users_path,
            )
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{port}"

            try:
                # Default web login omits raw token
                web_req = urllib.request.Request(
                    f"{base}/api/auth/login",
                    data=json.dumps({"username": "grid1", "password": "GridPass88!"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(web_req) as r:
                    web_body = json.loads(r.read().decode("utf-8"))
                    self.assertNotIn("token", web_body)

                # Native client login with include_token=True returns bearer token
                app_req = urllib.request.Request(
                    f"{base}/api/auth/login",
                    data=json.dumps(
                        {"username": "grid1", "password": "GridPass88!", "include_token": True}
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json", "Origin": "https://localhost"},
                    method="POST",
                )
                with urllib.request.urlopen(app_req) as r:
                    self.assertEqual(r.headers.get("Access-Control-Allow-Origin"), "https://localhost")
                    app_body = json.loads(r.read().decode("utf-8"))
                    grid_token = app_body["token"]
                    self.assertTrue(grid_token)

                # Cookie-less Bearer authentication works for search and enforces RBAC
                search_req = urllib.request.Request(
                    f"{base}/api/search?q={urllib.parse.quote('路灯')}&limit=3",
                    headers={"Authorization": f"Bearer {grid_token}"},
                )
                with urllib.request.urlopen(search_req) as r:
                    self.assertEqual(r.status, 200)
                    self.assertGreater(len(json.loads(r.read().decode("utf-8"))["results"]), 0)

                rbac_req = urllib.request.Request(
                    f"{base}/api/auth/users",
                    headers={"Authorization": f"Bearer {grid_token}"},
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(rbac_req)
                self.assertEqual(ctx.exception.code, 403)

                bad_req = urllib.request.Request(
                    f"{base}/api/search?q=test",
                    headers={"Authorization": "Bearer invalid.token"},
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_req)
                self.assertEqual(ctx.exception.code, 401)

                # CORS preflight allows Capacitor/app origins and blocks arbitrary third-party sites
                opt_ok = urllib.request.Request(
                    f"{base}/api/auth/login",
                    headers={"Origin": "capacitor://localhost"},
                    method="OPTIONS",
                )
                with urllib.request.urlopen(opt_ok) as r:
                    self.assertEqual(r.status, 204)
                    self.assertEqual(r.headers.get("Access-Control-Allow-Origin"), "capacitor://localhost")

                opt_bad = urllib.request.Request(
                    f"{base}/api/auth/login",
                    headers={"Origin": "https://evil.example.com"},
                    method="OPTIONS",
                )
                with urllib.request.urlopen(opt_bad) as r:
                    self.assertEqual(r.status, 204)
                    self.assertIsNone(r.headers.get("Access-Control-Allow-Origin"))
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
