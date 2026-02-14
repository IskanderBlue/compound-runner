#!/usr/bin/env python
"""Quality checks for PDF-derived building code maps.

Intended for CodeChronicleMapping gate usage.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SECTION_NUMBER_RE = re.compile(r"^\d+(?:\.\d+)+$")


def _parse_expect_title(values: list[str]) -> dict[str, str]:
    expected: dict[str, str] = {}
    for raw in values:
        if "=" not in raw:
            raise ValueError(f"Invalid --expect-title value (missing '='): {raw!r}")
        section_id, title = raw.split("=", 1)
        section_id = section_id.strip()
        title = title.strip()
        if not section_id or not title:
            raise ValueError(f"Invalid --expect-title value: {raw!r}")
        expected[section_id] = title
    return expected


def _bbox_area(bbox: dict[str, object]) -> float:
    left = float(bbox.get("l", 0))
    right = float(bbox.get("r", 0))
    top = float(bbox.get("t", 0))
    bottom = float(bbox.get("b", 0))
    return abs((right - left) * (top - bottom))


def _is_multipage(section: dict[str, object]) -> bool:
    pages = section.get("pages")
    if isinstance(pages, list) and len(pages) > 1:
        return True
    page_start = section.get("page_start")
    page_end = section.get("page_end")
    if isinstance(page_start, int) and isinstance(page_end, int) and page_end > page_start:
        return True
    bboxes = section.get("bboxes")
    if isinstance(bboxes, list) and len(bboxes) > 1:
        return True
    return False


def _has_continuation_metadata(section: dict[str, object]) -> bool:
    continuation_keys = (
        "continues_on_next_page",
        "continuation",
        "continued_from_page",
        "continued_to_page",
        "page_span",
    )
    return any(key in section for key in continuation_keys)


def run_checks(
    map_data: dict[str, object],
    *,
    expected_titles: dict[str, str],
    min_bbox_area: float,
) -> list[str]:
    errors: list[str] = []
    sections = map_data.get("sections")
    if not isinstance(sections, list):
        return ["Map is missing top-level 'sections' list"]

    seen_ids: set[str] = set()
    for idx, section in enumerate(sections):
        if not isinstance(section, dict):
            errors.append(f"Section[{idx}] is not an object")
            continue

        sid = section.get("id")
        title = section.get("title")

        if not isinstance(sid, str) or not sid.strip():
            errors.append(f"Section[{idx}] missing valid 'id'")
            continue
        if sid in seen_ids:
            errors.append(f"Duplicate section id: {sid}")
        seen_ids.add(sid)

        if not isinstance(title, str) or not title.strip():
            errors.append(f"Section {sid}: missing valid 'title'")
        else:
            clean_title = title.strip()
            if clean_title == sid or SECTION_NUMBER_RE.match(clean_title):
                errors.append(f"Section {sid}: title looks like a section number, not a heading ({clean_title!r})")

        bbox = section.get("bbox")
        if isinstance(bbox, dict):
            area = _bbox_area(bbox)
            if area <= 0:
                errors.append(f"Section {sid}: bbox has zero/negative area")
            elif area < min_bbox_area:
                errors.append(f"Section {sid}: bbox area {area:.1f} is below min threshold {min_bbox_area:.1f}")

        if _is_multipage(section) and not _has_continuation_metadata(section):
            errors.append(f"Section {sid}: appears multi-page but has no continuation metadata")

    for sid, expected_title in expected_titles.items():
        match = next((s for s in sections if isinstance(s, dict) and s.get("id") == sid), None)
        if match is None:
            errors.append(f"Expected title check failed: section {sid} not found")
            continue
        actual = str(match.get("title", "")).strip()
        if actual != expected_title:
            errors.append(
                f"Expected title check failed for {sid}: got {actual!r}, expected {expected_title!r}"
            )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Check PDF map quality invariants")
    parser.add_argument("--map", dest="map_path", type=Path, required=True, help="Path to map JSON")
    parser.add_argument(
        "--expect-title",
        action="append",
        default=[],
        help="Expected section heading in form <section_id>=<title>; pass multiple times",
    )
    parser.add_argument(
        "--min-bbox-area",
        type=float,
        default=200.0,
        help="Minimum acceptable bbox area for sections that include bbox (default: 200)",
    )
    args = parser.parse_args()

    try:
        expected_titles = _parse_expect_title(args.expect_title)
    except ValueError as exc:
        print(f"ERROR: {exc}")
        return 2

    if not args.map_path.exists():
        print(f"ERROR: map file not found: {args.map_path}")
        return 2

    payload = json.loads(args.map_path.read_text(encoding="utf-8"))
    errors = run_checks(
        payload,
        expected_titles=expected_titles,
        min_bbox_area=args.min_bbox_area,
    )
    if errors:
        print("PDF map quality checks FAILED:")
        for err in errors:
            print(f"- {err}")
        return 1

    print("PDF map quality checks PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
