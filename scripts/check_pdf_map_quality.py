#!/usr/bin/env python
"""Quality checks for PDF-derived building code maps.

Intended for CodeChronicleMapping gate usage.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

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


def _bbox_area(bbox: dict[str, Any]) -> float:
    left = float(bbox.get("l", 0))
    right = float(bbox.get("r", 0))
    top = float(bbox.get("t", 0))
    bottom = float(bbox.get("b", 0))
    return abs((right - left) * (top - bottom))


def _is_multipage(section: dict[str, Any]) -> bool:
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


def _has_continuation_metadata(section: dict[str, Any]) -> bool:
    continuation_keys = (
        "continues_on_next_page",
        "continuation",
        "continued_from_page",
        "continued_to_page",
        "page_span",
    )
    return any(key in section for key in continuation_keys)


def run_checks(
    map_data: dict[str, Any],
    *,
    expected_titles: dict[str, str],
    min_bbox_area: float,
) -> list[str]:
    errors: list[str] = []
    provisions = map_data.get("provisions")
    if not isinstance(provisions, list):
        return ["Map is missing top-level 'provisions' list"]

    seen_ids: set[str] = set()
    for idx, provision in enumerate(provisions):
        if not isinstance(provision, dict):
            errors.append(f"Provision[{idx}] is not an object")
            continue

        pid = provision.get("id")
        title = provision.get("title")

        if not isinstance(pid, str) or not pid.strip():
            errors.append(f"Provision[{idx}] missing valid 'id'")
            continue
        if pid in seen_ids:
            errors.append(f"Duplicate provision id: {pid}")
        seen_ids.add(pid)

        if not isinstance(title, str) or not title.strip():
            errors.append(f"Provision {pid}: missing valid 'title'")
        else:
            clean_title = title.strip()
            if clean_title == pid or SECTION_NUMBER_RE.match(clean_title):
                errors.append(f"Provision {pid}: title looks like a section number, not a heading ({clean_title!r})")

        bbox = provision.get("bbox")
        if isinstance(bbox, dict):
            area = _bbox_area(bbox)
            if area <= 0:
                errors.append(f"Provision {pid}: bbox has zero/negative area")
            elif area < min_bbox_area:
                errors.append(f"Provision {pid}: bbox area {area:.1f} is below min threshold {min_bbox_area:.1f}")

        if _is_multipage(provision) and not _has_continuation_metadata(provision):
            errors.append(f"Provision {pid}: appears multi-page but has no continuation metadata")

    for pid, expected_title in expected_titles.items():
        match = next((p for p in provisions if isinstance(p, dict) and p.get("id") == pid), None)
        if match is None:
            errors.append(f"Expected title check failed: provision {pid} not found")
            continue
        actual = str(match.get("title", "")).strip()
        if actual != expected_title:
            errors.append(
                f"Expected title check failed for {pid}: got {actual!r}, expected {expected_title!r}"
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
