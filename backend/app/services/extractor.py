from pathlib import Path
from typing import Any
import re
import pandas as pd
import fitz

ID_HEADERS = {"id", "sku", "code", "product id", "service id", "doctor id", "record id"}
NAME_HEADERS = {"name", "product", "product name", "item", "service", "service name", "doctor", "doctor name", "provider"}
POLICY_TERMS = {"policy", "cancellation", "return", "delivery", "refund", "reschedule"}

def _normalized(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().lower())

def _heading(text: str) -> str | None:
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    if first and len(first) <= 100 and (first.endswith(":") or first.isupper() or first.istitle()):
        return first.rstrip(":")
    return None

def _table_records(rows: list[list[Any]], *, category_id: str, source: str, page_num: int, table_num: int, warnings: list[str]) -> list[dict[str, Any]]:
    clean = [[str(cell or "").strip() for cell in row] for row in rows]
    clean = [row for row in clean if any(cell for cell in row)]
    if len(clean) < 2:
        warnings.append(f"PDF page {page_num}, table {table_num}: table has no data rows; retained as text where available.")
        return []
    headers = [cell or f"Column {i + 1}" for i, cell in enumerate(clean[0])]
    norm_headers = [_normalized(h) for h in headers]
    known_headers = ID_HEADERS | NAME_HEADERS | {"size", "sizes", "color", "colors", "colour", "colours", "fabric", "price", "availability", "ingredient", "ingredients", "usage", "warning", "variant", "deliverable", "deliverables", "timeline", "conditions", "specialty", "specialization", "timings", "fee", "fees", "appointment", "policy", "cancellation", "returns", "delivery"}
    if not any(header in known_headers for header in norm_headers):
        warnings.append(f"PDF page {page_num}, table {table_num}: no recognized category headers; first row was treated as column labels.")
    id_index = next((i for i, h in enumerate(norm_headers) if h in ID_HEADERS), None)
    name_index = next((i for i, h in enumerate(norm_headers) if h in NAME_HEADERS), None)
    category_type = {"boutique": "product", "cosmetics": "product", "agency": "service", "clinic": "doctor"}.get(category_id, "table_record")
    policy_table = category_id == "clinic" and any(any(term in h for term in POLICY_TERMS) for h in norm_headers)
    record_type = "policy" if policy_table else category_type
    output = []
    for row_num, row in enumerate(clean[1:], 1):
        fields = [(headers[i], value) for i, value in enumerate(row[:len(headers)]) if value]
        if not fields:
            continue
        name = row[name_index] if name_index is not None and name_index < len(row) else ""
        record_id = row[id_index] if id_index is not None and id_index < len(row) else f"p{page_num}-t{table_num}-r{row_num}"
        if not name:
            name = record_id
        text = f"{record_type.title()}: {name}\n" + "\n".join(f"{key}: {value}" for key, value in fields)
        output.append({"text": text, "source": source, "location": f"Page {page_num}, table {table_num}, row {row_num}", "page": page_num, "record_id": record_id, "record_name": name, "record_type": record_type, "section_heading": None})
    return output

def extract(path: Path, business_id: str, image_root: Path, category_id: str = "") -> tuple[list[dict[str, Any]], dict[str, Any]]:
    suffix = path.suffix.lower()
    chunks: list[dict[str, Any]] = []
    stats: dict[str, Any] = {"page_count": 0, "sheet_count": 0, "image_count": 0, "warnings": []}
    image_dir = image_root / business_id
    image_dir.mkdir(parents=True, exist_ok=True)
    if suffix == ".pdf":
        with fitz.open(path) as doc:
            stats["page_count"] = len(doc)
            for page_num, page in enumerate(doc, 1):
                tables = []
                try:
                    tables = page.find_tables().tables
                except Exception as exc:
                    stats["warnings"].append(f"Tables on PDF page {page_num} could not be inspected: {exc}")
                table_rects = []
                table_chunks = []
                for table_num, table in enumerate(tables, 1):
                    try:
                        rows = table.extract()
                        if not rows:
                            stats["warnings"].append(f"PDF page {page_num}, table {table_num}: extraction returned no rows; page text was retained.")
                        records = _table_records(rows, category_id=category_id, source=path.name, page_num=page_num, table_num=table_num, warnings=stats["warnings"])
                        if records:
                            table_chunks.extend(records)
                        elif rows:
                            fallback = "Table: " + "\n".join(" | ".join(str(cell or "") for cell in row) for row in rows)
                            table_chunks.append({"text": fallback, "source": path.name, "location": f"Page {page_num}, table {table_num}", "page": page_num, "record_id": None, "record_name": None, "record_type": "narrative", "section_heading": "Table"})
                        if rows and getattr(table, "bbox", None):
                            table_rects.append(fitz.Rect(table.bbox))
                    except Exception as exc:
                        stats["warnings"].append(f"Table extraction failed on PDF page {page_num}, table {table_num}; its text was retained with the page text: {exc}")
                body_blocks = []
                for block in page.get_text("blocks"):
                    rect = fitz.Rect(block[:4])
                    overlap = max((rect & table_rect).get_area() / max(rect.get_area(), 1) for table_rect in table_rects) if table_rects else 0
                    if overlap < 0.5 and len(block) > 4 and str(block[4]).strip():
                        body_blocks.append(str(block[4]).strip())
                body = "\n".join(body_blocks).strip()
                if body:
                    chunks.append({"text": body, "source": path.name, "location": f"Page {page_num}", "page": page_num, "record_id": None, "record_name": None, "record_type": "narrative", "section_heading": _heading(body)})
                chunks.extend(table_chunks)
                for idx, image in enumerate(page.get_images(full=True), 1):
                    try:
                        extracted = doc.extract_image(image[0])
                        target = image_dir / f"page-{page_num}-{idx}.{extracted['ext']}"
                        target.write_bytes(extracted["image"])
                        stats["image_count"] += 1
                    except Exception as exc:
                        stats["warnings"].append(f"Embedded image {idx} could not be extracted from PDF page {page_num}: {exc}")
    elif suffix in {".xlsx", ".xls", ".csv"}:
        if suffix == ".csv":
            sheets = {"CSV": pd.read_csv(path, dtype=str).fillna("")}
        else:
            sheets = pd.read_excel(path, sheet_name=None, dtype=str, engine="openpyxl" if suffix == ".xlsx" else None)
        stats["sheet_count"] = len(sheets)
        for sheet, frame in sheets.items():
            frame = frame.fillna("")
            headers = [str(col) for col in frame.columns]
            for start in range(0, len(frame), 12):
                rows = frame.iloc[start:start + 12]
                for offset, row in enumerate(rows.itertuples(index=False, name=None), 1):
                    values = [(headers[i], str(value)) for i, value in enumerate(row) if str(value).strip()]
                    if not values:
                        continue
                    record_type = {"boutique": "product", "cosmetics": "product", "agency": "service", "clinic": "doctor"}.get(category_id, "table_record")
                    name = next((value for key, value in values if _normalized(key) in NAME_HEADERS), f"row-{start + offset + 1}")
                    record_id = next((value for key, value in values if _normalized(key) in ID_HEADERS), f"{sheet}-row-{start + offset + 1}")
                    text = f"{record_type.title()}: {name}\n" + "\n".join(f"{key}: {value}" for key, value in values)
                    chunks.append({"text": text, "source": path.name, "location": f"Sheet {sheet}, row {start + offset + 1}", "page": None, "sheet": sheet, "record_id": record_id, "record_name": name, "record_type": record_type, "section_heading": None})
        if suffix == ".xlsx":
            try:
                from openpyxl import load_workbook
                wb = load_workbook(path, read_only=False, data_only=True)
                for ws in wb.worksheets:
                    for idx, image in enumerate(ws._images, 1):
                        (image_dir / f"{ws.title}-image-{idx}.png").write_bytes(image._data())
                        stats["image_count"] += 1
            except Exception as exc:
                stats["warnings"].append(f"Embedded workbook images could not all be extracted: {exc}")
    else:
        raise ValueError("Unsupported file type. Upload PDF, XLSX, XLS, or CSV.")
    if suffix == ".pdf" and stats["page_count"] and not chunks:
        stats["warnings"].append("No selectable PDF text or extractable tables found; scanned pages may need OCR, which is not enabled.")
    return chunks, stats

def profile_chunks(profile: dict[str, Any], category_id: str) -> list[dict[str, Any]]:
    lines = [f"{key.replace('_', ' ').title()}: {value}" for key, value in profile.items() if value]
    return [{"text": "Business profile\n" + "\n".join(lines), "source": "Business profile", "location": "Business profile", "page": None, "category_id": category_id, "record_id": None, "record_name": None, "record_type": "narrative", "section_heading": "Business profile"}] if lines else []