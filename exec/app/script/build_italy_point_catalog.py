#!/usr/bin/env python3
"""Extract every populated point-table row without importing the running backend.

The output keeps source sheet/row and the original address expression so that
duplicate labels and variant-specific points cannot silently overwrite one another.
"""

import json
import re
from pathlib import Path

from generate_point_labels import address_start, bit_index, nest_labels, read_workbook


ROOT = Path(__file__).resolve().parents[3]
SOURCE = next((ROOT / "docs/pointTable").glob("*Italy*V0.16*.xlsx"))
OUTPUT = ROOT / "exec/app/constent/italy_point_catalog.json"
LABELS = ROOT / "docs/zh_italy_v0.16.json"


def variant(sheet, row):
    if not sheet.startswith("PCS System"):
        return "both"
    if row < 239 or 582 <= row < 623:
        return "10MW"
    if 239 <= row < 463 or 623 <= row < 665:
        return "5.5MW"
    return "both"


def rows_for_variant(catalog, sheet, register, project):
    selected = "10MW" if project == 1 else "5.5MW"
    return (point for point in catalog if point["sheet"].startswith(sheet)
            and point["register"] == register
            and point["variant"] in (selected, "both"))


def main():
    workbook = read_workbook(SOURCE)
    catalog = []
    labels = {}
    bit_sheets = {}
    for sheet, rows in workbook.items():
        if "Status&Alarm" in sheet:
            # Preserve every cell: these sheets contain several side-by-side
            # bit tables, often with distinct register headings in each block.
            bit_sheets[sheet] = [{"row": row, "cells": cells} for row, cells in rows]
            group = labels.setdefault(sheet.split("(")[0].strip(), {})
            for row, cells in rows:
                for en_col, zh_col in (("B", "C"), ("H", "I"), ("N", "O"),
                                       ("U", "V"), ("AA", "AB"), ("AG", "AH")):
                    en, zh = cells.get(en_col, "").strip(), cells.get(zh_col, "").strip()
                    if not en or not zh or en == "Name" or zh == "名称":
                        continue
                    key = re.sub(r"\s+", " ", en)
                    if key in group:
                        key = f"{key} [{row}:{en_col}]"
                    group[key] = zh
            continue
        section = "input"
        for row, cells in rows:
            marker = " ".join(cells.get(k, "") for k in ("B", "C"))
            if ("保持寄存器" in marker or "Holding Register" in marker
                    or "03/06/16" in marker or "03/16" in marker):
                section = "holding"
            elif "只读寄存器" in marker or "Input  Registers" in marker:
                section = "input"
            expr = cells.get("D", "")
            try:
                address = address_start(expr)
            except (ValueError, SyntaxError, TypeError):
                continue
            en, zh = cells.get("B", ""), cells.get("C", "")
            if not en and not zh:
                continue
            entry = {
                "sheet": sheet, "row": row, "variant": variant(sheet, row),
                "register": section, "address": address, "expression": expr,
                "en": en, "zh": zh, "scale": cells.get("G", ""),
                "type": cells.get("H", ""),
                "description_en": cells.get("E", ""),
                "description_zh": cells.get("F", ""),
            }
            catalog.append(entry)
            group = labels.setdefault(sheet.split("(")[0].strip(), {})
            key = re.sub(r"\s+", " ", en).strip() or f"row_{row}"
            # Row suffix retains separate translations for repeated English labels.
            if key in group:
                key = f"{key} [{row}]"
            group[key] = zh
    OUTPUT.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUTPUT.parent / "italy_status_alarm_catalog.json").write_text(
        json.dumps(bit_sheets, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    bits = [
        {"sheet": sheet, "word": word, "bit": bit, "labels": candidates}
        for (sheet, word, bit), candidates in sorted(bit_index(workbook).items())
    ]
    (OUTPUT.parent / "italy_bit_catalog.json").write_text(
        json.dumps(bits, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # The frontend translation file uses the dotted API keys as nested keys.
    # Keep both variant-specific names; equal translations share one key.
    import sys
    sys.path.insert(0, str(ROOT / "exec/app"))
    from constent.italy_points import parameter
    api_labels = {}
    for project in (1, 2):
        for sheet in ("System", "PCS System", "MV System", "Battery System"):
            for register in ("input", "holding"):
                seen = set()
                for point in rows_for_variant(catalog, sheet, register, project):
                    item = parameter(point)
                    if item is None or not point["zh"]:
                        continue
                    name = item["name"]
                    if name in seen:
                        name += f"At{point['address']}"
                    seen.add(name)
                    if name in api_labels and api_labels[name] != point["zh"]:
                        name += f"At{point['address']}"
                    api_labels[name] = point["zh"]
    for sheet, translations in labels.items():
        if "Status&Alarm" not in sheet:
            continue
        for english, chinese in translations.items():
            key = re.sub(r"[^A-Za-z0-9]+", "_", english).strip("_")
            if key and chinese:
                api_labels[f"alarm.{key}"] = chinese
    for item in bits:
        sheet_key = re.sub(r"[^A-Za-z0-9]+", "_", item["sheet"].split("(")[0]).strip("_")
        word_key = re.sub(r"[^A-Za-z0-9]+", "_", item["word"].split("（")[0]).strip("_")
        if item["labels"] and item["labels"][0].get("zh"):
            api_labels[f"alarmBits.{sheet_key}.{word_key}.bit{item['bit']}"] = item["labels"][0]["zh"]
    LABELS.write_text(json.dumps(nest_labels(api_labels), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(catalog)} register rows; {len(labels)} sheets")


if __name__ == "__main__":
    main()
