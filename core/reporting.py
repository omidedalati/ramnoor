# core/reporting.py
# -*- coding: utf-8 -*-
# گزارش‌گیری: جمع وزن و هزینه (بدون Flask/Blueprint/side effects)
from __future__ import annotations

from typing import Any, Dict, List

from core.common import to_str, to_float


def report_sum_weight_and_cost(lines: List[Dict[str, Any]]) -> Dict[str, Any]:
    total_weight = 0.0
    has_weight = False

    total_cost = 0.0
    has_cost = False

    for ln in (lines or []):
        kind = to_str(ln.get("line_kind"))

        if kind == "pipe":
            w = to_float(ln.get("weight_kg"), None)
            if w is not None:
                total_weight += float(w)
                has_weight = True

            c = to_float(ln.get("material_cost"), None)
            if c is not None:
                total_cost += float(c)
                has_cost = True

        elif kind == "ring":
            w = to_float(ln.get("weight_kg"), None)
            if w is not None:
                total_weight += float(w)
                has_weight = True

            c1 = to_float(ln.get("material_cost"), None)
            if c1 is not None:
                total_cost += float(c1)
                has_cost = True

            c2 = to_float(ln.get("laser_cost"), None)
            if c2 is not None:
                total_cost += float(c2)
                has_cost = True

        elif kind == "wage":
            c = to_float(ln.get("total_cost"), None)
            if c is not None:
                total_cost += float(c)
                has_cost = True

    return {
        "total_weight_kg": total_weight if has_weight else None,
        "total_cost": total_cost if has_cost else None,
    }
