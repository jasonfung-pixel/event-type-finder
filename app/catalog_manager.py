"""Multi-format knowledge base upload parser, merger, and persistence utilities."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import subprocess
import urllib.error
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree as ET

from app.llm import LLMConfig, _call_chat_completions, _parse_llm_json
from data.build_catalog import parse_markdown_text

SUPPORTED_EXTENSIONS = {".md", ".markdown", ".txt", ".csv", ".tsv", ".json", ".xlsx", ".docx", ".pdf"}

HEADER_ALIASES = {
    "sector": {"板块", "四大板块", "所属板块", "sector"},
    "l1_code": {"一级代码", "一级编码", "分类代码", "l1_code", "code"},
    "l1_name": {"一级标签", "一级分类", "大类", "事件大类", "l1_name", "l1", "category"},
    "subcat": {"子类", "小类", "分组", "subcat", "subcategory"},
    "seq": {"序号", "编号", "seq", "no"},
    "l2": {"二级标签", "二级分类", "事件名称", "事件类型", "名称", "标题", "l2", "name", "title"},
    "l3": {"三级标签", "三级分类", "细类", "细分项", "l3"},
    "note": {"备注", "说明", "适用范围", "描述", "判定标准", "note", "notes", "description", "remark"},
    "keywords": {"关键词", "标签", "近义词", "检索词", "keywords", "tags"},
    "id": {"id", "唯一id", "编码id"},
}

KEYWORD_SPLIT_RE = re.compile(r"[,，、;；|\s]+")


def _decode_text_bytes(raw_bytes: bytes) -> str:
    """Decode uploaded text bytes supporting UTF-8, UTF-8-SIG, and GB18030."""
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("文件编码无法识别，请保存为 UTF-8 或 GBK/GB18030 编码后重试。")


def _normalize_item(raw: dict, idx: int) -> dict | None:
    """Normalize a raw dict into canonical catalog item format, or return None if empty."""
    l2 = str(raw.get("l2", "")).strip()
    l3 = str(raw.get("l3", "")).strip()
    l1_name = str(raw.get("l1_name", "")).strip() or "未分类"
    sector = str(raw.get("sector", "")).strip() or "通用治理"
    subcat = str(raw.get("subcat", "")).strip()
    if not (l2 or l3 or raw.get("l1_name")):
        return None
    if not l2:
        l2 = l3 or l1_name

    seq = str(raw.get("seq", "")).strip()
    raw_code = str(raw.get("l1_code", "")).strip()
    l1_code = raw_code.zfill(2) if raw_code.isdigit() else (raw_code or "99")
    note = str(raw.get("note", "")).strip()

    kw_val = raw.get("keywords", [])
    if isinstance(kw_val, str):
        keywords = [k.strip() for k in KEYWORD_SPLIT_RE.split(kw_val) if k.strip()]
    elif isinstance(kw_val, list):
        keywords = [str(k).strip() for k in kw_val if str(k).strip()]
    else:
        keywords = []

    item_id = str(raw.get("id", "")).strip() or f"{l1_code}-{seq or idx:0>3}"
    path_parts = [sector, f"{l1_code} {l1_name}"]
    if subcat and subcat != l2:
        path_parts.append(subcat)
    if l2:
        path_parts.append(l2)
    if l3 and l3 != l2:
        path_parts.append(l3)

    return {
        "id": item_id,
        "seq": seq,
        "sector": sector,
        "l1_code": l1_code,
        "l1_name": l1_name,
        "subcat": subcat,
        "l2": l2,
        "l3": l3 if l3 != l2 else "",
        "note": note,
        "keywords": list(dict.fromkeys(keywords)),
        "path": str(raw.get("path", "")).strip() or " > ".join(path_parts),
    }


def _rows_to_items(
    rows: list[list[str]],
    default_sector: str = "",
    default_l1_code: str = "",
    default_l1_name: str = "",
) -> list[dict]:
    """Convert tabular rows (with flexible header detection) into normalized items."""
    cleaned_rows = [[c.strip().replace("**", "") for c in row] for row in rows if any(c.strip() for c in row)]
    if not cleaned_rows:
        return []

    header = cleaned_rows[0]
    col_map: dict[int, str] = {}
    for col_idx, cell in enumerate(header):
        key = cell.strip().lower()
        for field, aliases in HEADER_ALIASES.items():
            if key in aliases:
                col_map[col_idx] = field
                break

    has_header = bool(col_map)
    data_rows = cleaned_rows[1:] if has_header else cleaned_rows
    if not has_header:
        # Positional fallback: 2 cols -> (l2, note); 3+ -> (sector, l1_name, l2, l3, note)
        ncols = max(len(r) for r in data_rows)
        if ncols == 2:
            col_map = {0: "l2", 1: "note"}
        elif ncols == 3:
            col_map = {0: "l1_name", 1: "l2", 2: "note"}
        elif ncols == 4:
            col_map = {0: "sector", 1: "l1_name", 2: "l2", 3: "note"}
        else:
            col_map = {0: "sector", 1: "l1_name", 2: "l2", 3: "l3", 4: "note"}

    items: list[dict] = []
    prev_sector = default_sector
    prev_l1_code = default_l1_code
    prev_l1_name = default_l1_name
    prev_l2 = ""

    for idx, row in enumerate(data_rows, 1):
        record: dict = {}
        for col_idx, field in col_map.items():
            if col_idx < len(row):
                val = row[col_idx].strip()
                record[field] = "" if val == "/" else val

        # Support merged/omitted hierarchy cells across consecutive rows
        if record.get("sector"):
            prev_sector = record["sector"]
        elif prev_sector:
            record["sector"] = prev_sector

        if record.get("l1_code"):
            prev_l1_code = record["l1_code"]
        elif prev_l1_code and not record.get("l1_name"):
            record["l1_code"] = prev_l1_code

        if record.get("l1_name"):
            prev_l1_name = record["l1_name"]
            if not record.get("l1_code"):
                prev_l1_code = ""
        elif prev_l1_name:
            record["l1_name"] = prev_l1_name
            if prev_l1_code and not record.get("l1_code"):
                record["l1_code"] = prev_l1_code

        if record.get("l2"):
            prev_l2 = record["l2"]
        elif record.get("l3") and prev_l2:
            record["l2"] = prev_l2

        norm = _normalize_item(record, idx)
        if norm:
            items.append(norm)
    return items


def _parse_json_bytes(raw_bytes: bytes) -> tuple[list[dict], str]:
    payload = json.loads(_decode_text_bytes(raw_bytes))
    source = ""
    if isinstance(payload, dict) and isinstance(payload.get("items"), list):
        raw_items = payload["items"]
        source = str(payload.get("source", "")).strip()
    elif isinstance(payload, list):
        raw_items = payload
    else:
        raise ValueError("JSON 文件需为包含 items 数组的对象，或事件对象数组。")

    items: list[dict] = []
    for idx, entry in enumerate(raw_items, 1):
        if isinstance(entry, dict):
            norm = _normalize_item(entry, idx)
            if norm:
                items.append(norm)
    return items, source


def _parse_csv_bytes(raw_bytes: bytes, delimiter: str | None = None) -> list[dict]:
    text = _decode_text_bytes(raw_bytes)
    if delimiter is None:
        sample = text[:2048]
        if "\t" in sample and sample.count("\t") >= sample.count(","):
            delimiter = "\t"
        else:
            delimiter = ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    return _rows_to_items(list(reader))


def _col_ref_to_idx(ref: str) -> int:
    """Convert Excel cell reference like 'C12' into zero-based column index 2."""
    letters = "".join(ch for ch in ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def _parse_xlsx_bytes(raw_bytes: bytes) -> list[dict]:
    """Parse .xlsx sheets natively via zipfile and XML ElementTree."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError("XLSX 文件损坏或不是有效的 Excel (.xlsx) 文档。") from exc

    with zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall(".//{*}si"):
                text = "".join(t.text or "" for t in si.findall(".//{*}t"))
                shared_strings.append(text)

        sheet_names = sorted(
            name
            for name in zf.namelist()
            if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
        )
        if not sheet_names:
            raise ValueError("XLSX 文件中未找到工作表。")

        all_items: list[dict] = []
        for sheet_name in sheet_names:
            root = ET.fromstring(zf.read(sheet_name))
            rows: list[list[str]] = []
            for row_el in root.findall(".//{*}sheetData/{*}row"):
                cells_by_col: dict[int, str] = {}
                max_col = -1
                seq_col = 0
                for c_el in row_el.findall("{*}c"):
                    ref = c_el.attrib.get("r", "")
                    col_idx = _col_ref_to_idx(ref) if ref else seq_col
                    seq_col = col_idx + 1
                    ctype = c_el.attrib.get("t", "")
                    val = ""
                    if ctype == "s":
                        v_el = c_el.find("{*}v")
                        if v_el is not None and v_el.text and v_el.text.isdigit():
                            s_idx = int(v_el.text)
                            if 0 <= s_idx < len(shared_strings):
                                val = shared_strings[s_idx]
                    elif ctype == "inlineStr":
                        val = "".join(t.text or "" for t in c_el.findall(".//{*}t"))
                    else:
                        v_el = c_el.find("{*}v")
                        if v_el is not None and v_el.text is not None:
                            val = v_el.text
                    cells_by_col[col_idx] = val.strip()
                    max_col = max(max_col, col_idx)
                if max_col >= 0:
                    rows.append([cells_by_col.get(i, "") for i in range(max_col + 1)])
            all_items.extend(_rows_to_items(rows))
        return all_items


def _parse_docx_bytes(raw_bytes: bytes) -> list[dict]:
    """Parse Word .docx tables or structured bullet/heading paragraphs via stdlib."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError("DOCX 文件损坏或不是有效的 Word (.docx) 文档。") from exc

    with zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError("DOCX 文件缺少正文 word/document.xml。")
        root = ET.fromstring(zf.read("word/document.xml"))

    items: list[dict] = []
    for tbl in root.findall(".//{*}tbl"):
        rows: list[list[str]] = []
        for tr in tbl.findall("./{*}tr"):
            row = [
                "".join(t.text or "" for t in tc.findall(".//{*}t")).strip()
                for tc in tr.findall("./{*}tc")
            ]
            if any(row):
                rows.append(row)
        items.extend(_rows_to_items(rows))

    if items:
        return items

    # Fallback: extract structured text paragraphs if no tables were present
    paragraphs = [
        "".join(t.text or "" for t in p.findall(".//{*}t")).strip()
        for p in root.findall(".//{*}body/{*}p")
    ]
    md_text = "\n".join(p for p in paragraphs if p)
    return _parse_markdown_or_text(md_text)


def _parse_markdown_or_text(text: str) -> list[dict]:
    """Parse SKILL-style taxonomy markdown, generic markdown tables, or section bullet lines."""
    structured = parse_markdown_text(text)
    if structured["items"]:
        return structured["items"]

    # Try generic pipe-delimited markdown tables
    items: list[dict] = []
    current_table: list[list[str]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("|"):
            if line.startswith("|---") or line.startswith("|:---"):
                continue
            cols = [c.strip() for c in line.strip("|").split("|")]
            current_table.append(cols)
        else:
            if current_table:
                items.extend(_rows_to_items(current_table))
                current_table = []
    if current_table:
        items.extend(_rows_to_items(current_table))
    if items:
        return items

    # Fallback for explicit headings + bulleted/numbered/colon lines (avoid swallowing narrative prose)
    sector = "自定义分类"
    l1_code = "90"
    l1_name = "导入条目"
    has_headings = False
    idx = 0
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(">") or line == "---":
            continue
        if line.startswith("## "):
            sector = line[3:].strip()
            has_headings = True
            continue
        if line.startswith("### "):
            heading = line[4:].strip()
            has_headings = True
            m = re.match(r"^(\d+)\s+(.+)$", heading)
            if m:
                l1_code, l1_name = m.group(1).zfill(2), m.group(2).strip()
            else:
                l1_name = heading
            continue

        is_bullet = bool(re.match(r"^(?:[-*•]|\d+[、.)）])\s+", line))
        clean = re.sub(r"^(?:[-*•]|\d+[、.)）])\s+", "", line).strip()
        if not clean:
            continue
        parts = re.split(r"[：:]", clean, maxsplit=1)
        has_colon = len(parts) == 2 and 1 <= len(parts[0].strip()) <= 32
        if not (is_bullet or has_colon or (has_headings and len(clean) <= 32 and not clean.endswith("。"))):
            continue

        idx += 1
        l2 = parts[0].strip()
        note = parts[1].strip() if len(parts) > 1 else ""
        if len(l2) > 48 and not has_colon:
            continue
        norm = _normalize_item(
            {"sector": sector, "l1_code": l1_code, "l1_name": l1_name, "l2": l2, "note": note},
            idx,
        )
        if norm:
            items.append(norm)
    return items


def _is_header_row(row: list[str]) -> bool:
    """Return True if at least one cell matches a known catalog column header."""
    for cell in row:
        key = cell.strip().lower().replace("**", "")
        if any(key in aliases for aliases in HEADER_ALIASES.values()):
            return True
    return False


def _extract_pdf_content(raw_bytes: bytes) -> tuple[list[dict], str]:
    """Extract tables (with preceding heading context) and plain text from PDF bytes."""
    try:
        import fitz  # PyMuPDF

        try:
            doc = fitz.open(stream=raw_bytes, filetype="pdf")
        except Exception as exc:
            raise ValueError("PDF 文件损坏或格式无效。") from exc

        tables: list[dict] = []
        texts: list[str] = []
        ctx_sector = ""
        ctx_l1_code = ""
        ctx_l1_name = ""

        with doc:
            for page in doc:
                texts.append(page.get_text("text") or "")
                events: list[tuple[float, str, object]] = []
                for blk in page.get_text("blocks") or []:
                    if len(blk) >= 5 and isinstance(blk[4], str) and blk[4].strip():
                        events.append((float(blk[1]), "text", blk[4]))
                if hasattr(page, "find_tables"):
                    try:
                        found = page.find_tables()
                        for tab in found.tables:
                            rows = [
                                [str(cell or "").replace("\n", " ").strip() for cell in row]
                                for row in tab.extract()
                            ]
                            if any(any(c for c in r) for r in rows):
                                y0 = float(tab.bbox[1]) if getattr(tab, "bbox", None) else 0.0
                                events.append((y0, "table", rows))
                    except Exception:
                        pass

                events.sort(key=lambda pair: pair[0])
                for _, kind, payload in events:
                    if kind == "text":
                        for ln in str(payload).splitlines():
                            s = ln.strip()
                            sec_m = re.match(
                                r"^(?:##\s*)?[一二三四五六七八九十]+、\s*(.+?)(?:[（(](\d+-\d+)[）)])?$",
                                s,
                            )
                            if sec_m:
                                ctx_sector = sec_m.group(1).strip()
                                continue
                            l1_m = re.match(r"^(?:###\s*)?(\d{2})\s+([^\d\s]{2,24})$", s)
                            if l1_m:
                                ctx_l1_code, ctx_l1_name = l1_m.group(1), l1_m.group(2).strip()
                    else:
                        tables.append(
                            {
                                "rows": payload,
                                "sector": ctx_sector,
                                "l1_code": ctx_l1_code,
                                "l1_name": ctx_l1_name,
                            }
                        )
        return tables, "\n".join(texts)
    except ImportError:
        pass

    pdf_reader_cls = None
    try:
        from pypdf import PdfReader

        pdf_reader_cls = PdfReader
    except ImportError:
        try:
            from PyPDF2 import PdfReader

            pdf_reader_cls = PdfReader
        except ImportError:
            pass

    if pdf_reader_cls is not None:
        try:
            reader = pdf_reader_cls(io.BytesIO(raw_bytes))
            texts = [(page.extract_text() or "") for page in reader.pages]
            return [], "\n".join(texts)
        except Exception as exc:
            raise ValueError("PDF 文件损坏或加密无法读取。") from exc

    if shutil.which("pdftotext"):
        try:
            proc = subprocess.run(
                ["pdftotext", "-layout", "-", "-"],
                input=raw_bytes,
                capture_output=True,
                timeout=30,
                check=True,
            )
            return [], proc.stdout.decode("utf-8", errors="replace")
        except (subprocess.SubprocessError, OSError) as exc:
            raise ValueError(f"PDF 文本提取失败：{exc}") from exc

    if not raw_bytes.lstrip().startswith(b"%PDF"):
        raise ValueError("PDF 文件损坏或格式无效。")
    return [], _extract_pdf_text_stdlib(raw_bytes)


def _extract_pdf_text_stdlib(raw_bytes: bytes) -> str:
    """Best-effort pure-stdlib text extraction from simple/FlateDecode PDF streams."""
    chunks: list[bytes] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\n?endstream", raw_bytes, flags=re.DOTALL):
        body = m.group(1)
        try:
            chunks.append(zlib.decompress(body))
        except zlib.error:
            chunks.append(body)
    if not chunks:
        chunks.append(raw_bytes)

    lines: list[str] = []
    for chunk in chunks:
        for bt in re.findall(rb"BT(.*?)ET", chunk, flags=re.DOTALL):
            parts = []
            for lit in re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*(?:Tj|'|\"|TJ)", bt):
                decoded = lit.replace(rb"\(", b"(").replace(rb"\)", b")").replace(rb"\\", b"\\")
                parts.append(decoded.decode("latin1", errors="ignore"))
            if parts:
                lines.append(" ".join(p.strip() for p in parts if p.strip()))
    return "\n".join(lines)


def _parse_pdf_tables(tables: list[dict | list[list[str]]]) -> list[dict]:
    """Parse extracted PDF tables, carrying column headers and headings across page breaks."""
    items: list[dict] = []
    active_header: list[str] | None = None
    for entry in tables:
        if isinstance(entry, dict):
            raw_table = entry.get("rows", [])
            def_sector = str(entry.get("sector", ""))
            def_l1_code = str(entry.get("l1_code", ""))
            def_l1_name = str(entry.get("l1_name", ""))
        else:
            raw_table = entry
            def_sector = def_l1_code = def_l1_name = ""

        cleaned = [
            [c.strip().replace("**", "") for c in row]
            for row in raw_table
            if any(c.strip() for c in row)
        ]
        if not cleaned:
            continue
        if _is_header_row(cleaned[0]):
            active_header = cleaned[0]
            rows = [cleaned[0], *[r for r in cleaned[1:] if r != active_header]]
        elif active_header and len(cleaned[0]) == len(active_header):
            rows = [active_header, *[r for r in cleaned if r != active_header]]
        else:
            rows = cleaned
        items.extend(
            _rows_to_items(
                rows,
                default_sector=def_sector,
                default_l1_code=def_l1_code,
                default_l1_name=def_l1_name,
            )
        )
    return items


def _parse_pdf_text_lines(text: str) -> list[dict]:
    """Parse multi-column spaced lines or numbered governance lists from extracted PDF text."""
    col_rows: list[list[str]] = []
    in_table = False
    items: list[dict] = []
    sector = "通用治理"
    l1_code = "90"
    l1_name = "PDF导入条目"

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or re.match(r"^[-—\s\d/]+$", line):
            continue

        sec_m = re.match(r"^(?:##\s*)?[一二三四五六七八九十]+、\s*(.+?)(?:[（(](\d+-\d+)[）)])?$", line)
        if sec_m:
            if col_rows:
                items.extend(_rows_to_items(col_rows, sector, l1_code, l1_name))
                col_rows = []
                in_table = False
            sector = sec_m.group(1).strip()
            continue

        l1_m = re.match(r"^(?:###\s*)?(\d{2})\s+([^\d\s]{2,24})$", line)
        if l1_m:
            if col_rows:
                items.extend(_rows_to_items(col_rows, sector, l1_code, l1_name))
                col_rows = []
                in_table = False
            l1_code, l1_name = l1_m.group(1), l1_m.group(2).strip()
            continue

        cols = [c.strip() for c in re.split(r"\s{2,}|\t", line) if c.strip()]
        if len(cols) >= 2:
            if _is_header_row(cols):
                if col_rows:
                    items.extend(_rows_to_items(col_rows, sector, l1_code, l1_name))
                    col_rows = []
                col_rows.append(cols)
                in_table = True
                continue
            if in_table and col_rows:
                col_rows.append(cols)
                continue

        num_m = re.match(r"^(\d{1,3})[、.\s]+([^\s：:]{2,36})(?:\s{2,}|\s*[：:]\s*)(.+)$", line)
        if num_m:
            norm = _normalize_item(
                {
                    "seq": num_m.group(1),
                    "sector": sector,
                    "l1_code": l1_code,
                    "l1_name": l1_name,
                    "l2": num_m.group(2).strip(),
                    "note": num_m.group(3).strip(),
                },
                len(items) + 1,
            )
            if norm:
                items.append(norm)

    if col_rows:
        items.extend(_rows_to_items(col_rows, sector, l1_code, l1_name))
    return items


def _extract_pdf_items_with_llm(
    text: str,
    llm_config: LLMConfig,
    transport=None,
) -> list[dict]:
    """Use configured text LLM to structure narrative or irregular PDF text into catalog items."""
    sender = transport or _call_chat_completions
    snippet = text.strip()[:12000]
    system_prompt = (
        "你是社会治理事件知识库整理助手。请从给定的 PDF 提取文本中梳理事件分类条目。\n"
        "严格返回 JSON："
        '{"items": [{"sector": "所属板块(如经济生态/平安法治/公共服务/党建统领)", '
        '"l1_code": "两位代码如09", "l1_name": "一级标签", "l2": "二级事件名称", '
        '"l3": "三级细分项(无则空字符串)", "note": "判定说明或备注", "keywords": ["关键词1", "关键词2"]}]}'
    )
    try:
        raw = sender(
            llm_config,
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"PDF 文本内容如下：\n{snippet}"},
            ],
        )
        parsed = _parse_llm_json(raw)
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"PDF 结构化识别失败：{exc}") from exc

    items: list[dict] = []
    for idx, entry in enumerate(parsed.get("items", []), 1):
        if isinstance(entry, dict):
            norm = _normalize_item(entry, idx)
            if norm:
                items.append(norm)
    return items


def _parse_pdf_bytes(
    raw_bytes: bytes,
    llm_config: LLMConfig | None = None,
    transport=None,
) -> list[dict]:
    """Parse uploaded PDF tables or structured text (with optional LLM structuring fallback)."""
    tables, text = _extract_pdf_content(raw_bytes)
    if tables:
        table_items = _parse_pdf_tables(tables)
        if table_items:
            return table_items

    cleaned_text = text.strip()
    if len(cleaned_text) < 10:
        raise ValueError(
            "该 PDF 未检测到可选中文字（可能是纯图片扫描版 PDF），"
            "请先进行 OCR 文字识别或导出为 .xlsx / .docx / .csv / .md 后上传。"
        )

    line_items = _parse_pdf_text_lines(cleaned_text)
    if line_items:
        return line_items

    md_items = _parse_markdown_or_text(cleaned_text)
    if md_items:
        return md_items

    if llm_config and llm_config.enabled:
        return _extract_pdf_items_with_llm(cleaned_text, llm_config, transport=transport)

    raise ValueError("未能从 PDF 中识别出标准事件分类条目，建议配置文字模型后重试，或使用 .csv/.xlsx 模板导入。")


def parse_uploaded_knowledge_file(
    filename: str,
    raw_bytes: bytes,
    llm_config: LLMConfig | None = None,
    transport=None,
) -> tuple[list[dict], str]:
    """Parse an uploaded knowledge base file into normalized catalog items and source hint."""
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"暂不支持 {ext or '该'} 格式，请上传 .pdf / .md / .csv / .tsv / .xlsx / .docx / .json / .txt 文件。"
        )
    if not raw_bytes:
        raise ValueError("上传的文件为空，请检查后重试。")

    if ext == ".json":
        items, source_hint = _parse_json_bytes(raw_bytes)
    elif ext in (".csv", ".tsv"):
        items, source_hint = _parse_csv_bytes(raw_bytes, "\t" if ext == ".tsv" else None), ""
    elif ext == ".xlsx":
        items, source_hint = _parse_xlsx_bytes(raw_bytes), ""
    elif ext == ".docx":
        items, source_hint = _parse_docx_bytes(raw_bytes), ""
    elif ext == ".pdf":
        items, source_hint = _parse_pdf_bytes(raw_bytes, llm_config=llm_config, transport=transport), ""
    else:
        items, source_hint = _parse_markdown_or_text(_decode_text_bytes(raw_bytes)), ""

    if not items:
        raise ValueError("未能从文件中解析出有效的事件分类条目，请检查表头或格式后重试。")
    return items, source_hint


def rebuild_catalog(items: list[dict], title: str, source: str) -> dict:
    """Recompute sector ranges, L1 category counts, and deduplicated IDs for a list of items."""
    normalized: list[dict] = []
    used_ids: set[str] = set()
    l1_meta: dict[tuple[str, str], dict] = {}
    sector_codes: dict[str, list[str]] = {}

    for idx, raw in enumerate(items, 1):
        item = dict(raw)
        sector = item.get("sector", "").strip() or "通用治理"
        l1_code = item.get("l1_code", "").strip() or "99"
        l1_name = item.get("l1_name", "").strip() or "未分类"
        base_id = item.get("id", "").strip() or f"{l1_code}-{idx:0>3}"
        item_id = base_id
        suffix = 2
        while item_id in used_ids:
            item_id = f"{base_id}-{suffix}"
            suffix += 1
        used_ids.add(item_id)
        item["id"] = item_id
        normalized.append(item)

        key = (l1_code, l1_name)
        if key not in l1_meta:
            l1_meta[key] = {
                "code": l1_code,
                "name": l1_name,
                "sector": sector,
                "count": 0,
            }
        l1_meta[key]["count"] += 1
        sector_codes.setdefault(sector, []).append(l1_code)

    sectors_meta = []
    for sector, codes in sector_codes.items():
        uniq_codes = sorted(set(codes))
        code_range = uniq_codes[0] if len(uniq_codes) == 1 else f"{uniq_codes[0]}-{uniq_codes[-1]}"
        sectors_meta.append({"name": sector, "code_range": code_range})

    return {
        "title": title,
        "source": source,
        "total_items": len(normalized),
        "sectors": sectors_meta,
        "l1_categories": sorted(l1_meta.values(), key=lambda x: (x["code"], x["name"])),
        "items": normalized,
    }


def apply_catalog_upload(
    current_catalog: dict,
    filename: str,
    raw_bytes: bytes,
    mode: str = "merge",
    source: str = "",
    llm_config: LLMConfig | None = None,
    transport=None,
) -> tuple[dict, dict]:
    """Parse uploaded file and merge with or replace current catalog."""
    parsed_items, parsed_source = parse_uploaded_knowledge_file(
        filename, raw_bytes, llm_config=llm_config, transport=transport
    )
    clean_mode = "replace" if mode == "replace" else "merge"
    clean_source = source.strip() or parsed_source or f"用户上传：{Path(filename).name}"

    if clean_mode == "replace":
        new_catalog = rebuild_catalog(
            parsed_items,
            title=current_catalog.get("title", "社会治理数字化平台事件标签分类目录"),
            source=clean_source,
        )
        stats = {
            "mode": "replace",
            "added": len(new_catalog["items"]),
            "updated": 0,
            "total": new_catalog["total_items"],
            "filename": Path(filename).name,
        }
        return new_catalog, stats

    merged = [dict(item) for item in current_catalog.get("items", [])]
    by_id = {item["id"]: i for i, item in enumerate(merged)}
    by_tuple = {
        (item["sector"], item["l1_name"], item["l2"], item["l3"]): i
        for i, item in enumerate(merged)
    }

    added = 0
    updated = 0
    for item in parsed_items:
        t_key = (item["sector"], item["l1_name"], item["l2"], item["l3"])
        match_idx = by_id.get(item["id"])
        if match_idx is None:
            match_idx = by_tuple.get(t_key)

        if match_idx is not None:
            existing = dict(merged[match_idx])
            merged_kws = list(dict.fromkeys([*existing.get("keywords", []), *item.get("keywords", [])]))
            if item.get("note"):
                existing["note"] = item["note"]
            existing["keywords"] = merged_kws
            if item.get("subcat"):
                existing["subcat"] = item["subcat"]
            merged[match_idx] = existing
            updated += 1
        else:
            merged.append(item)
            new_idx = len(merged) - 1
            by_id[item["id"]] = new_idx
            by_tuple[t_key] = new_idx
            added += 1

    base_source = current_catalog.get("source", "").strip()
    combined_source = f"{base_source} + {clean_source}" if base_source and clean_source not in base_source else (base_source or clean_source)
    new_catalog = rebuild_catalog(
        merged,
        title=current_catalog.get("title", "社会治理数字化平台事件标签分类目录"),
        source=combined_source,
    )
    stats = {
        "mode": "merge",
        "added": added,
        "updated": updated,
        "total": new_catalog["total_items"],
        "filename": Path(filename).name,
    }
    return new_catalog, stats


def save_catalog_atomic(catalog_path: Path, catalog: dict) -> None:
    """Persist catalog JSON atomically to avoid partial writes under concurrent traffic."""
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = catalog_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_path, catalog_path)
