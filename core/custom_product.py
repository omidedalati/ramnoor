# core/custom_product.py
# -*- coding: utf-8 -*-
# ✅ فایل تجمیعی/سازگاری (Facade)
# فقط فانکشن‌ها — بدون Flask/Blueprint/side effects
#
# هدف:
# - بعد از ماژولار کردن (common/keys/pipe/ring/item_detail/reporting)
#   این فایل فقط برای سازگاری importهای قدیمی نگه داشته می‌شود.
# - منطق اصلی در فایل‌های جدید است.

from __future__ import annotations

# ----------------------------
# Common helpers
# ----------------------------
from core.common import (
    is_blank,
    to_str,
    to_float,
    round_f,
    normalize_item_key,
)

# ----------------------------
# Item detail payload (Popup)
# ----------------------------
from core.item_detail import build_item_detail_payload

# ----------------------------
# Pipe module
# ----------------------------
from core.pipe import (
    pipe_allowed_operations,
    pipe_validate_selected_operations,
    pipe_build_size_text,
    pipe_build_hover_text,
    pipe_extract_spec_from_row,
    pipe_calc_weight_and_price,
    pipe_build_main_line,
    pipe_build_operation_wage_lines,
)

# ----------------------------
# Ring module
# ----------------------------
from core.ring import (
    STEEL_DENSITY_SHEET_KG_M3,
    circle_perimeter_mm,
    ring_weight_kg,
    ring_chain_laser_for_sequence,
    pick_laser_rates_from_rows,
    ring_calc_costs,
    ring_build_main_line,
    build_rings_from_pipe_sequence,
)

# ----------------------------
# Reporting
# ----------------------------
from core.reporting import report_sum_weight_and_cost


__all__ = [
    # common
    "is_blank",
    "to_str",
    "to_float",
    "round_f",
    "normalize_item_key",
    # item detail
    "build_item_detail_payload",
    # pipe
    "pipe_allowed_operations",
    "pipe_validate_selected_operations",
    "pipe_build_size_text",
    "pipe_build_hover_text",
    "pipe_extract_spec_from_row",
    "pipe_calc_weight_and_price",
    "pipe_build_main_line",
    "pipe_build_operation_wage_lines",
    # ring
    "STEEL_DENSITY_SHEET_KG_M3",
    "circle_perimeter_mm",
    "ring_weight_kg",
    "ring_chain_laser_for_sequence",
    "pick_laser_rates_from_rows",
    "ring_calc_costs",
    "ring_build_main_line",
    "build_rings_from_pipe_sequence",
    # reporting
    "report_sum_weight_and_cost",
]
