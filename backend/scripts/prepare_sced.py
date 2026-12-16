"""Rebuild the pinned NCES SCED13 national course baseline, entirely offline.

Only Python's standard library is required. This reads the official workbook's
active course sheet; it does not author a workbook or invent state offerings.
Run ``python scripts/prepare_sced.py --check`` to verify reproducible artifacts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "curriculum"
SOURCE = DATA / "sources" / "SCEDv13File_508.xlsx"
SUBJECTS = DATA / "sources" / "subject-areas.json"
SOURCE_SHA256 = "7d15439b558caf74e95d0f8f5d0226a342ecce8992573ebd815b755bbe1058ef"
SOURCE_URL = "https://ies.ed.gov/sites/default/files/national-forum-education-statistics-nfes/document/2025/11/SCEDv13File_508.xlsx"
SOURCE_PAGE = "https://ies.ed.gov/use-work/non-data-collection-program/nfes-national-forum-education-statistics/school-courses-exchange-data-sced"
SHEET = "SCED 13.0"
VERSION = "13.0"
RETRIEVED_AT = "2026-11-12"
NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def canonical_hash(value: Any) -> str:
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8"))


def read_sheet(archive: ZipFile, name: str) -> list[tuple[int, dict[str, str]]]:
    """Resolve worksheet relationships; preserve row numbers and shared text."""
    shared = []
    if "xl/sharedStrings.xml" in archive.namelist():
        tree = ET.fromstring(archive.read("xl/sharedStrings.xml"))
        shared = ["".join(item.itertext()) for item in tree.findall("s:si", NS)]
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    selected = next((sheet for sheet in workbook.findall("s:sheets/s:sheet", NS) if sheet.attrib["name"] == name), None)
    if selected is None:
        raise ValueError(f"Missing expected worksheet: {name}")
    relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    targets = {relationship.attrib["Id"]: relationship.attrib["Target"] for relationship in relationships}
    target = targets[selected.attrib[f"{{{REL_NS}}}id"]]
    path = target.lstrip("/") if target.startswith("/") else "xl/" + target
    worksheet = ET.fromstring(archive.read(path))
    result = []
    for row in worksheet.findall("s:sheetData/s:row", NS):
        cells = {}
        for cell in row.findall("s:c", NS):
            column = re.sub(r"[0-9]", "", cell.attrib["r"])
            if cell.find("s:f", NS) is not None:
                raise ValueError(f"Unexpected formula in source data: {name}!{cell.attrib['r']}")
            value = cell.findtext("s:v", default="", namespaces=NS)
            if cell.attrib.get("t") == "s":
                value = shared[int(value)]
            elif cell.attrib.get("t") == "inlineStr":
                inline = cell.find("s:is", NS)
                value = "".join(inline.itertext()) if inline is not None else ""
            cells[column] = value
        if any(value.strip() for value in cells.values()):
            result.append((int(row.attrib["r"]), cells))
    return result


def explicit_grade(title: str) -> int | None:
    """Use only a literal grade in the title; -1=PK, 0=K, 1..12=grade."""
    title = title.casefold()
    if "pre-kindergarten" in title:
        return -1
    if "kindergarten" in title:
        return 0
    found = re.search(r"\bgrade (\d{1,2})\b", title) or re.search(r"\b(\d{1,2})(?:st|nd|rd|th) grade\b", title)
    if found:
        grade = int(found.group(1))
        if 1 <= grade <= 12:
            return grade
        raise ValueError(f"Unsupported explicit grade in {title}")
    return None


def prepare(source: Path = SOURCE) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    raw = source.read_bytes()
    if sha256(raw) != SOURCE_SHA256:
        raise ValueError("Source workbook digest differs from the reviewed SCED13 release; review changes before updating this pipeline")
    subject_source = json.loads(SUBJECTS.read_text(encoding="utf-8"))
    subjects = subject_source["subjects"]
    with ZipFile(source) as workbook:
        rows = read_sheet(workbook, SHEET)
        archived = read_sheet(workbook, "SCED Archived Courses")
        overview = read_sheet(workbook, "Overview")
    if rows[0] != (1, {"A": "Course Title", "B": "SCED Course Code", "C": "Course Description", "D": "Change Status"}):
        raise ValueError("Unexpected SCED13 source column layout")
    courses = []
    seen = set()
    for source_row, cells in rows[1:]:
        raw_code = cells.get("B", "").strip()
        if not re.fullmatch(r"[0-9]{1,5}", raw_code):
            raise ValueError(f"Invalid course code at {SHEET}!B{source_row}")
        code = raw_code.zfill(5)
        if code in seen:
            raise ValueError(f"Duplicate active course code: {code}")
        seen.add(code)
        subject_code = code[:2]
        if subject_code not in subjects:
            raise ValueError(f"Missing official subject-area label for {subject_code}")
        title, description, change = (cells.get(key, "").strip() for key in ("A", "C", "D"))
        if not title or not description or not change or "archiv" in change.casefold():
            raise ValueError(f"Missing/archived active record at {SHEET}!A{source_row}:D{source_row}")
        grade = explicit_grade(title)
        course = {
            "code": code, "title": title, "description": description,
            "subject_area_code": subject_code, "subject_area_title": subjects[subject_code],
            "source_row": source_row, "source_sheet": SHEET,
            "version": VERSION, "source_url": SOURCE_URL,
            "status": "active", "change_status": change,
            "grade_min": grade, "grade_max": grade,
            "grade_basis": "explicit_course_title" if grade is not None else "not_specified",
        }
        course["content_sha256"] = canonical_hash(course)
        courses.append(course)
    courses.sort(key=lambda course: course["code"])
    subject_counts = Counter(course["subject_area_code"] for course in courses)
    if len(courses) != 1791 or len(subject_counts) != 24 or set(subject_counts) != set(subjects):
        raise ValueError("SCED13 expected course/subject coverage mismatch")
    archived_count = sum(bool(re.fullmatch(r"[0-9]{1,5}", cells.get("B", "").strip())) for _, cells in archived)
    authorship = next(cells["A"] for row, cells in overview if row == 9)
    manifest = {
        "schema_version": 1, "id": "nces-sced-13.0",
        "title": "NCES School Courses for the Exchange of Data (SCED) Version 13.0",
        "version": VERSION, "publisher": "U.S. Department of Education, Institute of Education Sciences, National Center for Education Statistics",
        "source_url": SOURCE_URL, "source_page": SOURCE_PAGE,
        "source_file": "sources/SCEDv13File_508.xlsx", "source_sha256": sha256(raw),
        "normalized_file": "courses.json", "normalized_sha256": sha256(json_bytes(courses)),
        "retrieved_at": RETRIEVED_AT, "source_downloaded_at": "2026-11-11",
        "current_release_verified_at": RETRIEVED_AT,
        "course_count": len(courses), "subject_count": len(subject_counts),
        "subjects": [{"code": code, "title": subjects[code], "course_count": subject_counts[code]} for code in sorted(subjects)],
        "subject_labels_source": subject_source,
        "source_sheet": SHEET, "source_row_range": {"first": 2, "last": 1792},
        "archived_course_rows_excluded": archived_count,
        "change_status_counts": dict(sorted(Counter(course["change_status"] for course in courses).items())),
        "explicit_grade_count": sum(course["grade_min"] is not None for course in courses),
        "prekindergarten_course_count": sum(course["grade_min"] == -1 for course in courses),
        "grade_encoding": {"-1": "Pre-kindergarten", "0": "Kindergarten", "1..12": "Explicit numbered grade", "null": "Not specified by the source course title"},
        "scope": "Complete active national SCED13 course classification; prior-to-secondary and secondary courses. Not a state adoption, availability, enrollment, standards-alignment, or actual-offering inventory.",
        "state_offerings_included": False,
        "normalization": [
            "Read only SCED 13.0 columns A:D; retain original one-based workbook row numbers.",
            "Restore five-digit codes with leading zeros and sort by code; subject area is the first two digits.",
            "Trim only leading/trailing whitespace from titles, descriptions and change statuses; preserve source wording and interior text.",
            "Copy explicit title grades only; preserve all active codes including 14 pre-kindergarten classifications. Do not infer generic grade eligibility.",
            "content_sha256 hashes each row without the hash field using UTF-8, sorted JSON keys, compact separators and unescaped Unicode.",
            "normalized_sha256 hashes the entire courses.json file bytes, including its final newline.",
        ],
        "rights": {
            "status": "public_domain_us_government_material",
            "attribution": "National Center for Education Statistics, U.S. Department of Education, School Courses for the Exchange of Data Version 13.0.",
            "basis": "Official NCES-produced course-classification descriptions. The workbook identifies NCES staff as its completers; the IES Style Guide states that material originally created or produced by the Department is public domain. No separate restrictions appear in the selected active-course sheet.",
            "policy_url": "https://nces.ed.gov/statprog/styleguide/pdf/styleguide_body.pdf",
            "policy_location": "IES Style Guide, printed page 14, Copyright",
            "supplementary_policy_url": "https://www.ed.gov/about/contact-us/faqs/Publications",
            "source_authorship_location": "Overview!A9", "source_authorship_statement": authorship,
            "scope": "NCES classification metadata and source descriptions only; no license or endorsement of underlying AP/IB/vendor curricula, trademarks, artwork or logos is asserted.",
        },
        "source_notes": [
            "The source Overview A3 label says SCED 12.0, but its description, Overview title/A9, active sheet name and official Current SCED File page identify Version 13.0; the label is retained unchanged in the workbook.",
            "SCED Finder currently browses Version 12.0; course records are therefore sourced exclusively from the official Version 13.0 workbook. Finder contributes only the subject-heading labels.",
        ],
        "rebuild_command": "python scripts/prepare_sced.py --check",
    }
    return courses, manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if committed normalized artifacts differ from the pinned source")
    parser.add_argument("--output-dir", type=Path, default=DATA)
    args = parser.parse_args()
    courses, manifest = prepare()
    outputs = {"courses.json": json_bytes(courses), "manifest.json": json_bytes(manifest)}
    if args.check:
        for name, expected in outputs.items():
            path = args.output_dir / name
            if not path.is_file() or path.read_bytes() != expected:
                raise SystemExit(f"Source reconciliation failed: {path}")
        print(f"Verified {len(courses)} courses, {manifest['subject_count']} subjects; all normalized bytes match the pinned source.")
    else:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for name, content in outputs.items():
            (args.output_dir / name).write_bytes(content)
        print(f"Prepared {len(courses)} active SCED13 courses across {manifest['subject_count']} subject areas.")


if __name__ == "__main__":
    main()
