# core/archive_service.py
# -*- coding: utf-8 -*-
"""
سرویس مدیریت ارشیو و درفت محصولات سفارشی
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional
import re
from datetime import datetime

from core.db import db
from core.models import CustomProductArchive, CustomProductDraft, CustomProduct
from flask_login import current_user
from core.common import to_str, now_utc_plus_0330
from core.keys import norm_item_key

ADDITIONAL_ITEM_KEY_RE = re.compile(r"^additional-[^-]+-(\d+)$")


def _line_item_candidates(line: Dict[str, Any]) -> List[str]:
    if not isinstance(line, dict):
        return []
    out: List[str] = []
    for field in ("item_key", "item_name", "name", "sheet_item_key", "sheet_item_name"):
        raw = line.get(field)
        txt = to_str(raw).strip()
        if txt:
            out.append(txt)
    return out


def _line_candidate_keyset(line: Dict[str, Any]) -> set[str]:
    keys: set[str] = set()
    for candidate in _line_item_candidates(line):
        normalized = norm_item_key(candidate)
        if normalized:
            keys.add(normalized)
    return keys


def _line_matches_normalized(line: Dict[str, Any], normalized_targets: set[str]) -> bool:
    if not normalized_targets:
        return False
    return bool(_line_candidate_keyset(line) & normalized_targets)


def _same_dataset_and_item(left: Dict[str, Any], right: Dict[str, Any]) -> bool:
    if not isinstance(left, dict) or not isinstance(right, dict):
        return False
    left_dataset = to_str(left.get("dataset_key")).strip()
    right_dataset = to_str(right.get("dataset_key")).strip()
    if not left_dataset or left_dataset != right_dataset:
        return False
    return bool(_line_candidate_keyset(left) & _line_candidate_keyset(right))


# Helper: conservative merge of changes from our_bom into latest_bom
def _merge_bom_changes_into(latest_bom, our_bom):
    if not isinstance(latest_bom, list):
        latest_bom = []
    if not isinstance(our_bom, list):
        return latest_bom
    for our_ln in our_bom:
        if not isinstance(our_ln, dict):
            continue
        lid = our_ln.get('line_id') or our_ln.get('line_key') or ''
        matched = None
        for idx, exist_ln in enumerate(latest_bom):
            ek = exist_ln.get('line_id') or exist_ln.get('line_key') or ''
            if lid and ek and str(lid) == str(ek):
                matched = idx
                break
            # fallback to dataset_key + normalized item identity
            if _same_dataset_and_item(our_ln, latest_bom[idx]):
                matched = idx
                break
        if matched is not None:
            try:
                if 'unit_price' in our_ln:
                    latest_bom[matched]['unit_price'] = our_ln['unit_price']
                if 'price_per_kg' in our_ln:
                    latest_bom[matched]['price_per_kg'] = our_ln['price_per_kg']
                if 'weight_kg' in our_ln:
                    latest_bom[matched]['weight_kg'] = our_ln['weight_kg']
            except Exception:
                pass
    return latest_bom


# Safely update archive's bom and final_price with optimistic retries
def update_archive_bom_safely(
    arch_id: int,
    our_bom,
    new_final: float,
    attempts: int = 3,
    force_set: dict | None = None,
    total_weight_kg: float | None = None,
) -> bool:
    try:
        from sqlalchemy.orm.exc import StaleDataError
    except Exception:
        try:
            from sqlalchemy.orm import exc as orm_exc
            StaleDataError = orm_exc.StaleDataError
        except Exception:
            class StaleDataError(Exception):
                pass

    for attempt in range(attempts):
        try:
            latest = db.session.get(CustomProductArchive, arch_id)
            if not latest:
                return False
            latest_bom = latest.bom_json or []
            merged = _merge_bom_changes_into(latest_bom, our_bom)
            # apply force_set overrides if provided
            if force_set:
                try:
                    norm_force_set = {}
                    for k, v in (force_set or {}).items():
                        nk = norm_item_key(k)
                        if nk:
                            norm_force_set[nk] = v
                    # debug log force_set
                    try:
                        import os, datetime
                        log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                        os.makedirs(log_dir, exist_ok=True)
                        debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                        with open(debug_file, 'a', encoding='utf-8') as f:
                            f.write(f"{now_utc_plus_0330().isoformat()} arch={arch_id} force_set={force_set}\n")
                    except Exception:
                        pass
                    for idx, ln in enumerate(merged):
                        if not isinstance(ln, dict):
                            continue
                        line_keys = _line_candidate_keyset(ln)
                        if not line_keys:
                            continue
                        hit = None
                        for lk in line_keys:
                            if lk in norm_force_set:
                                hit = lk
                                break
                        if hit:
                            ln['price_per_kg'] = float(norm_force_set[hit])
                            ln['unit_price'] = float(norm_force_set[hit])
                    # debug log merged snapshot after applying force_set
                    try:
                        import os, datetime
                        log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                        os.makedirs(log_dir, exist_ok=True)
                        debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                        with open(debug_file, 'a', encoding='utf-8') as f:
                            f.write(f"{now_utc_plus_0330().isoformat()} arch={arch_id} merged_after_force={merged}\n")
                    except Exception:
                        pass
                except Exception:
                    pass
            # Use explicit SQL UPDATE to reliably persist JSON changes and increment version
            try:
                import json as _json
                from sqlalchemy import text
                # Serialize merged JSON to ensure consistent storage
                bom_payload = _json.dumps(merged, ensure_ascii=False)
                new_total_weight = latest.total_weight_kg
                if total_weight_kg is not None:
                    try:
                        new_total_weight = float(total_weight_kg)
                    except Exception:
                        new_total_weight = latest.total_weight_kg
                db.session.execute(
                    text("""
                        UPDATE custom_product_archive
                        SET bom_json = :bom_json, final_price = :final_price, total_weight_kg = :total_weight_kg, version = version + 1
                        WHERE id = :id
                    """),
                    {"bom_json": bom_payload, "final_price": float(new_final or 0.0), "total_weight_kg": new_total_weight, "id": int(arch_id)}
                )
                db.session.commit()
                try:
                    import os, datetime
                    log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                    os.makedirs(log_dir, exist_ok=True)
                    debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                    with open(debug_file, 'a', encoding='utf-8') as f:
                        f.write(f"{now_utc_plus_0330().isoformat()} arch={arch_id} update_safely_ok attempt={attempt+1}\n")
                except Exception:
                    pass
                return True
            except Exception:
                try:
                    db.session.rollback()
                except Exception:
                    pass
                raise
        except StaleDataError:
            try:
                db.session.rollback()
            except Exception:
                pass
            continue
        except Exception:
            try:
                db.session.rollback()
            except Exception:
                pass
            break
    try:
        import os, datetime
        log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
        os.makedirs(log_dir, exist_ok=True)
        debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
        with open(debug_file, 'a', encoding='utf-8') as f:
            f.write(f"{now_utc_plus_0330().isoformat()} arch={arch_id} update_safely_failed\n")
    except Exception:
        pass
    return False


# ================================
# Archive Service
# ================================

def archive_product(
    product_id: int,
    product_code: str,
    product_name: str,
    product_desc: str,
    group_slug: Optional[str],
    subcategory_slug: Optional[str],
    primary_image_data: Optional[bytes],
    primary_image_filename: str,
    primary_image_mime: str,
    bom_json: Dict[str, Any],
    final_price: float,
    total_weight_kg: Optional[float] = None,
) -> CustomProductArchive:
    """
    ذخیره محصول در ارشیو دسته‌بندی
    """
    user_id = None
    try:
        if current_user and getattr(current_user, "is_authenticated", False):
            user_id = getattr(current_user, "id", None)
    except Exception:
        pass

    archive = CustomProductArchive(
        product_code=product_code,
        product_name=product_name,
        product_desc=product_desc,
        group_slug=group_slug,
        subcategory_slug=subcategory_slug,
        primary_image_data=primary_image_data,
        primary_image_filename=primary_image_filename,
        primary_image_mime=primary_image_mime,
        original_product_id=product_id,
        bom_json=bom_json,
        final_price=final_price,
        total_weight_kg=total_weight_kg,
        created_by_user_id=user_id,
    )
    db.session.add(archive)
    db.session.commit()
    return archive


def get_archive_by_group(group_slug: str, limit: Optional[int] = 100) -> List[CustomProductArchive]:
    """
    دریافت تمام محصولات ارشیو شده در یک گروه
    """
    q = CustomProductArchive.query.filter_by(
        group_slug=group_slug
    ).order_by(CustomProductArchive.created_at.desc())
    if limit is not None:
        q = q.limit(limit)
    items = q.all()
    for arch in items:
        _refresh_archive_item_if_needed(arch)
    return items


def get_archive_by_group_and_subcat(
    group_slug: str,
    subcategory_slug: str,
    limit: Optional[int] = 100
) -> List[CustomProductArchive]:
    """
    دریافت محصولات ارشیو شده در زیرمجموعه خاص
    """
    q = CustomProductArchive.query.filter_by(
        group_slug=group_slug,
        subcategory_slug=subcategory_slug
    ).order_by(CustomProductArchive.created_at.desc())
    if limit is not None:
        q = q.limit(limit)
    items = q.all()
    for arch in items:
        _refresh_archive_item_if_needed(arch)
    return items


def get_archive_item(archive_id: int) -> Optional[CustomProductArchive]:
    """
    دریافت یک آیتم ارشیو
    """
    item = db.session.get(CustomProductArchive, archive_id)
    if item:
        _refresh_archive_item_if_needed(item)
    return item


def _extract_overhead_percent_from_bom(bom: Any) -> float:
    overhead_percent = 0.0
    if not isinstance(bom, list):
        return overhead_percent
    try:
        for ln in bom:
            if isinstance(ln, dict) and (ln.get("line_kind") == "overhead" or ln.get("line_kind") == "سربار"):
                overhead_percent = float(ln.get("qty") or 0.0)
                break
    except Exception:
        overhead_percent = 0.0
    return overhead_percent


def _extract_additional_archive_id_from_line(line: Dict[str, Any]) -> Optional[int]:
    if not isinstance(line, dict):
        return None
    payload = line.get("payload") or line.get("payload_json") or {}
    if isinstance(payload, dict):
        for key in ("original_id", "archive_id", "source_id"):
            raw = payload.get(key)
            try:
                if raw is not None:
                    return int(raw)
            except Exception:
                pass

    lk = str(line.get("line_key") or line.get("line_id") or "")
    m = ADDITIONAL_ITEM_KEY_RE.match(lk)
    if m:
        try:
            return int(m.group(1))
        except Exception:
            return None
    return None


def sync_additional_items_in_bom(bom: Any) -> bool:
    if not isinstance(bom, list) or not bom:
        return False
    ids: List[int] = []
    for ln in bom:
        if isinstance(ln, dict) and ln.get("line_kind") == "additional_item":
            aid = _extract_additional_archive_id_from_line(ln)
            if aid:
                ids.append(aid)
    if not ids:
        return False

    try:
        items = CustomProductArchive.query.filter(CustomProductArchive.id.in_(ids)).all()
        by_id = {int(it.id): it for it in items}
    except Exception:
        return False

    changed = False
    for ln in bom:
        if not isinstance(ln, dict) or ln.get("line_kind") != "additional_item":
            continue
        aid = _extract_additional_archive_id_from_line(ln)
        if not aid:
            continue
        arch = by_id.get(aid)
        if not arch:
            continue

        new_unit_price = float(arch.final_price or 0.0)
        new_weight_kg = float(arch.total_weight_kg or 0.0)

        if float(ln.get("unit_price") or 0.0) != new_unit_price:
            ln["unit_price"] = new_unit_price
            changed = True
        if float(ln.get("weight_kg") or 0.0) != new_weight_kg:
            ln["weight_kg"] = new_weight_kg
            changed = True
        if (ln.get("title") or "") == "" and (arch.product_name or ""):
            ln["title"] = arch.product_name
            changed = True
        if (ln.get("description") or "") == "" and (arch.product_desc or ""):
            ln["description"] = arch.product_desc
            changed = True

        # keep payload reference
        payload = ln.get("payload")
        if not isinstance(payload, dict):
            payload = {}
        if payload.get("original_id") != arch.id:
            payload["original_id"] = arch.id
            ln["payload"] = payload

    return changed


def _refresh_archive_item_if_needed(arch: CustomProductArchive) -> bool:
    try:
        from core.custom_product_pricing import compute_pricing
        from core.models import CustomProductSettings
    except Exception:
        return False

    bom = arch.bom_json or []
    if not isinstance(bom, list) or not bom:
        return False

    # refresh additional items inside archive BOM
    sync_changed = sync_additional_items_in_bom(bom)

    # Determine settings (prefer archive creator's settings if available)
    st = None
    try:
        if arch.created_by_user_id:
            st = CustomProductSettings.query.filter_by(user_id=arch.created_by_user_id).first()
    except Exception:
        st = None
    if not st:
        st = CustomProductSettings()

    overhead_percent = _extract_overhead_percent_from_bom(bom)

    result = compute_pricing(
        bom_lines=bom,
        settings=st,
        include_galvanize=False,
        overhead_percent=overhead_percent,
    )

    new_price = result.get("totals", {}).get("grand_total") or 0.0
    new_weight = result.get("totals", {}).get("total_weight_kg") or 0.0

    computed_map = {
        to_str(ln.get("line_key") or ""): ln
        for ln in (result.get("computed_lines") or [])
    }

    changed = False
    def _s(v):
        try:
            return str(v) if v is not None else ""
        except Exception:
            return ""

    for ln in bom:
        if not isinstance(ln, dict):
            continue
        lk = _s(ln.get("line_key") or ln.get("line_id") or ln.get("id"))
        if lk and lk in computed_map:
            comp = computed_map[lk]
            up = comp.get("unit_price")
            if up is not None and float(up) != float(ln.get("unit_price") or 0.0):
                ln["unit_price"] = float(up)
                changed = True
            w = comp.get("weight_kg")
            if w is not None and float(w) != float(ln.get("weight_kg") or 0.0):
                ln["weight_kg"] = float(w)
                changed = True

    if sync_changed or changed or float(arch.final_price or 0.0) != float(new_price or 0.0) or float(arch.total_weight_kg or 0.0) != float(new_weight or 0.0):
        try:
            return update_archive_bom_safely(
                arch.id,
                bom,
                new_price,
                attempts=3,
                total_weight_kg=new_weight,
            )
        except Exception:
            return False

    return False


def delete_archive_item(archive_id: int) -> bool:
    """
    حذف یک آیتم ارشیو
    """
    try:
        item = db.session.get(CustomProductArchive, archive_id)
        if item:
            db.session.delete(item)
            db.session.commit()
            return True
    except Exception:
        db.session.rollback()
    return False


def recompute_archives_for_dataset_update(dataset_key: str, changed_item_keys: list) -> int:
    """
    Recompute affected archived products when a dataset (materials) is updated.

    - dataset_key: key from FILES (e.g., "sheet", "pipe")
    - changed_item_keys: list of item keys or names that changed in the dataset

    Returns the number of archive items updated.
    """
    updated_count = 0
    if not dataset_key or not changed_item_keys:
        return updated_count

    try:
        from core.custom_product_pricing import compute_pricing
        from core.models import CustomProductSettings
    except Exception:
        return updated_count

    normalized = {norm_item_key(k) for k in changed_item_keys if norm_item_key(k)}

    archives = CustomProductArchive.query.all()
    for arch in archives:
        try:
            bom = arch.bom_json or []
            if not isinstance(bom, list) or not bom:
                continue

            affected = False
            for ln in bom:
                if not isinstance(ln, dict):
                    continue
                if str(ln.get("dataset_key") or "") != str(dataset_key):
                    continue
                if _line_matches_normalized(ln, normalized):
                    affected = True
                    break

            if not affected:
                continue

            # Determine settings (prefer archive creator's settings if available)
            st = None
            try:
                if arch.created_by_user_id:
                    st = CustomProductSettings.query.filter_by(user_id=arch.created_by_user_id).first()
            except Exception:
                st = None
            if not st:
                st = CustomProductSettings()  # default in-memory settings

            # Try to infer overhead_percent from BOM (if there is a special overhead line)
            overhead_percent = 0.0
            try:
                for ln in bom:
                    if isinstance(ln, dict) and (ln.get("line_kind") == "overhead" or ln.get("line_kind") == "سربار"):
                        overhead_percent = float(ln.get("qty") or 0.0)
                        break
            except Exception:
                overhead_percent = 0.0

            result = compute_pricing(bom_lines=bom, settings=st, include_galvanize=False, overhead_percent=overhead_percent)
            new_price = result.get("totals", {}).get("grand_total") or 0

            # Update bom lines with computed unit prices where possible
            computed_map = {to_str(ln.get("line_key") or ""): ln for ln in (result.get("computed_lines") or [])}

            # Helper for safe str
            def _s(v):
                try:
                    return str(v) if v is not None else ""
                except Exception:
                    return ""

            changed = False
            arch_force_set = {}  # item_key -> enforced ppk for safe updater

            # keep original snapshot to detect concurrent updates and avoid clobbering
            try:
                import json as _json
                original_bom_serialized = _json.dumps(bom, sort_keys=True, ensure_ascii=False)
            except Exception:
                original_bom_serialized = None

            # Debug: prepare to log comparison
            try:
                import os, json, datetime
                log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                os.makedirs(log_dir, exist_ok=True)
                debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                with open(debug_file, 'a', encoding='utf-8') as f:
                    f.write(f"{now_utc_plus_0330().isoformat()} archive_id={arch.id} dataset_key={dataset_key} changed_items={list(normalized)}\n")
            except Exception:
                pass

            for ln in bom:
                if not isinstance(ln, dict):
                    continue
                lk = _s(ln.get("line_key") or ln.get("line_id") or ln.get("id"))
                comp = None
                if lk and lk in computed_map:
                    comp = computed_map[lk]

                # Fallback matching by dataset_key + item_key
                if not comp and isinstance(ln.get("dataset_key"), str) and str(ln.get("dataset_key")) == str(dataset_key):
                    if _line_matches_normalized(ln, normalized):
                        # try to find a computed line with matching item identity
                        target_keys = _line_candidate_keyset(ln)
                        for c in (result.get("computed_lines") or []):
                            if _line_candidate_keyset(c) & target_keys:
                                comp = c
                                break

                if not comp:
                    continue

                # update unit_price and weight_kg where available
                up = comp.get("unit_price")
                w = comp.get("weight_kg")

                try:
                    # log per-line comparison
                    import os, json, datetime
                    log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                    os.makedirs(log_dir, exist_ok=True)
                    debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                    with open(debug_file, 'a', encoding='utf-8') as f:
                        f.write(f"{now_utc_plus_0330().isoformat()} arch={arch.id} line_key={lk} old_up={float(ln.get('unit_price') or 0.0)} new_up={up} old_w={float(ln.get('weight_kg') or 0.0)} new_w={w}\n")
                except Exception:
                    pass

                # If compute result gives unit_price, apply it. If not (sometimes compute
                # derives price from dataset but not attached), try to fetch dataset price
                # directly for material-type lines and set both unit_price and price_per_kg.
                if up is None and isinstance(ln.get("dataset_key"), str) and str(ln.get("dataset_key")) in ("sheet", "pipe", "profile"):
                    try:
                        # lazy import helpers
                        from core.admin_service import load_table
                        from core.custom_product_pricing import _find_row, _row_price_per_kg_from_dataset
                        df, meta = load_table(str(ln.get("dataset_key")))
                        if df is not None and meta is not None:
                            item_k_raw = ln.get("item_key") or ln.get("item_name") or ln.get("name") or ""
                            row = _find_row(df, meta, item_k_raw, ln.get("item_name"))
                            if row:
                                ds_price = float(_row_price_per_kg_from_dataset(row, meta) or 0.0)
                                if ds_price and float(ds_price) != float(ln.get("unit_price") or 0.0):
                                    up = ds_price
                                    # set both unit_price and price_per_kg
                                    ln["unit_price"] = float(up)
                                    ln["price_per_kg"] = float(up)
                                    # record forced set for saver
                                    try:
                                        k_norm = norm_item_key(item_k_raw)
                                        if k_norm:
                                            arch_force_set[k_norm] = float(up)
                                    except Exception:
                                        pass
                                    changed = True
                                    try:
                                        import os, datetime
                                        log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                                        debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                                        with open(debug_file, 'a', encoding='utf-8') as f:
                                            f.write(f"{now_utc_plus_0330().isoformat()} arch={arch.id} FALLBACK_BY_DS line_key={lk} applied_ds_ppk={ds_price}\n")
                                    except Exception:
                                        pass
                    except Exception:
                        pass

                if up is not None and float(up) != float(ln.get("unit_price") or 0.0):
                    # For material datasets (e.g., sheet), treat computed unit_price as price/kg
                    # and update both unit_price and price_per_kg so the BOM reflects dataset values.
                    ln["unit_price"] = float(up)
                    try:
                        if str(ln.get("dataset_key") or "") == "sheet":
                            ln["price_per_kg"] = float(up)
                    except Exception:
                        pass
                    changed = True
                if w is not None and float(w) != float(ln.get("weight_kg") or 0.0):
                    ln["weight_kg"] = float(w)
                    changed = True

            # If something changed, persist archive update
            if changed or float(arch.final_price or 0.0) != float(new_price or 0.0):
                try:
                    # log the update intent
                    import os, json, datetime
                    log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                    os.makedirs(log_dir, exist_ok=True)
                    debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                    with open(debug_file, 'a', encoding='utf-8') as f:
                        f.write(f"{now_utc_plus_0330().isoformat()} arch={arch.id} will_update changed={changed} old_final={arch.final_price} new_final={new_price}\n")
                except Exception:
                    pass

                # detect concurrent modification: re-load current record and compare
                try:
                    current = db.session.get(CustomProductArchive, arch.id)
                    if original_bom_serialized is not None:
                        import json as _json
                        current_bom_serialized = _json.dumps(current.bom_json or [], sort_keys=True, ensure_ascii=False)
                        # if current BOM differs from what we loaded originally, attempt a few retries
                        if current_bom_serialized != original_bom_serialized:
                            retry_ok = False
                            for attempt in range(3):
                                try:
                                    # reload latest and attempt to merge our changes conservatively
                                    latest = db.session.get(CustomProductArchive, arch.id)
                                    latest_bom = latest.bom_json or []
                                    # Try to apply our computed changes onto the latest BOM by matching line_id or item_key
                                    for our_ln in bom:
                                        if not isinstance(our_ln, dict):
                                            continue
                                        lid = our_ln.get('line_id') or our_ln.get('line_key') or ''
                                        matched = None
                                        for idx, exist_ln in enumerate(latest_bom):
                                            ek = exist_ln.get('line_id') or exist_ln.get('line_key') or ''
                                            if lid and ek and str(lid) == str(ek):
                                                matched = idx
                                                break
                                            # fallback to dataset_key + normalized item identity
                                            if _same_dataset_and_item(our_ln, latest_bom[idx]):
                                                matched = idx
                                                break
                                        if matched is not None:
                                            # apply price/weight changes
                                            try:
                                                if 'unit_price' in our_ln:
                                                    latest_bom[matched]['unit_price'] = our_ln['unit_price']
                                                if 'price_per_kg' in our_ln:
                                                    latest_bom[matched]['price_per_kg'] = our_ln['price_per_kg']
                                                if 'weight_kg' in our_ln:
                                                    latest_bom[matched]['weight_kg'] = our_ln['weight_kg']
                                            except Exception:
                                                pass
                                    # attempt to commit merged changes safely
                                    try:
                                        ok = update_archive_bom_safely(latest.id, latest_bom, new_price, attempts=1, force_set=arch_force_set)
                                        if ok:
                                            try:
                                                import os, datetime
                                                log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                                                debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                                                with open(debug_file, 'a', encoding='utf-8') as f:
                                                    f.write(f"{now_utc_plus_0330().isoformat()} arch={arch.id} retry_ok attempt={attempt+1}\n")
                                            except Exception:
                                                pass
                                            updated_count += 1
                                            retry_ok = True
                                            break
                                    except Exception:
                                        pass
                                    # If update failed, continue retrying

                                except Exception:
                                    try:
                                        db.session.rollback()
                                    except Exception:
                                        pass
                            if not retry_ok:
                                try:
                                    # log skip
                                    import os, datetime
                                    log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                                    debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                                    with open(debug_file, 'a', encoding='utf-8') as f:
                                        f.write(f"{now_utc_plus_0330().isoformat()} arch={arch.id} skip_update concurrent_change_detected_final\n")
                                except Exception:
                                    pass
                                continue
                except Exception:
                    pass

                try:
                    ok = update_archive_bom_safely(arch.id, bom, new_price, attempts=3, force_set=arch_force_set)
                    try:
                        import os, datetime
                        log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                        debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                        with open(debug_file, 'a', encoding='utf-8') as f:
                            f.write(f"{now_utc_plus_0330().isoformat()} arch={arch.id} update_via_safemethod ok={ok}\n")
                    except Exception:
                        pass
                    if ok:
                        try:
                            latest_check = db.session.get(CustomProductArchive, arch.id)
                            import os, datetime
                            log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                            debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                            with open(debug_file, 'a', encoding='utf-8') as f:
                                f.write(f"{now_utc_plus_0330().isoformat()} arch={arch.id} post_commit_check final_price={latest_check.final_price} bom_snapshot={latest_check.bom_json}\n")
                        except Exception:
                            pass
                        updated_count += 1
                except Exception:
                    try:
                        db.session.rollback()
                    except Exception:
                        pass

        except Exception:
            try:
                db.session.rollback()
            except Exception:
                pass
            continue

    # Final pass: apply dataset-derived unit prices to any remaining affected archives to
    # mitigate concurrent-update races. For each archive, if any BOM line references
    # the dataset & changed items, force the line's unit_price from the dataset and
    # recompute totals to persist consistent final_price + BOM values.
    try:
        from core.admin_service import load_table
        from core.custom_product_pricing import _find_row, _row_price_per_kg_from_dataset, compute_pricing
        from core.models import CustomProductSettings
        for arch in CustomProductArchive.query.all():
            try:
                bom = arch.bom_json or []
                if not isinstance(bom, list) or not bom:
                    continue
                any_changed = False
                for ln in bom:
                    if not isinstance(ln, dict):
                        continue
                    if str(ln.get("dataset_key") or "") != str(dataset_key):
                        continue
                    if _line_matches_normalized(ln, normalized):
                        try:
                            df, meta = load_table(dataset_key)
                            if df is None or meta is None:
                                continue
                            lk = ln.get("item_key") or ln.get("item_name") or ln.get("name") or ""
                            row = _find_row(df, meta, lk, ln.get("item_name"))
                            if not row:
                                continue
                            ds_price = float(_row_price_per_kg_from_dataset(row, meta) or 0.0)
                            if ds_price:
                                old_ppk = float(ln.get("price_per_kg") or 0.0)
                                if float(ds_price) != old_ppk:
                                    # store price_per_kg and keep unit_price consistent
                                    ln["price_per_kg"] = float(ds_price)
                                    ln["unit_price"] = float(ds_price)
                                    any_changed = True
                                    try:
                                        import os, datetime
                                        log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                                        debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                                        with open(debug_file, 'a', encoding='utf-8') as f:
                                            f.write(f"{now_utc_plus_0330().isoformat()} FINAL_PASS arch={arch.id} updated_line item_key={lk} old_ppk={old_ppk} new_ppk={ds_price}\n")
                                    except Exception:
                                        pass
                        except Exception:
                            continue
                if any_changed:
                    try:
                        st = CustomProductSettings()
                        res = compute_pricing(bom_lines=bom, settings=st, include_galvanize=False, overhead_percent=0)
                        new_price = res.get("totals", {}).get("grand_total") or 0

                        # detect concurrent modification and attempt retries like in main pass
                        try:
                            import json as _json
                            original_bom_serialized = _json.dumps(bom, sort_keys=True, ensure_ascii=False)
                            current = db.session.get(CustomProductArchive, arch.id)
                            current_bom_serialized = _json.dumps(current.bom_json or [], sort_keys=True, ensure_ascii=False)
                            if current_bom_serialized != original_bom_serialized:
                                retry_ok = False
                                for attempt in range(3):
                                    try:
                                        latest = db.session.get(CustomProductArchive, arch.id)
                                        latest_bom = latest.bom_json or []
                                        # apply our bom changes onto latest_bom conservatively
                                        for our_ln in bom:
                                            if not isinstance(our_ln, dict):
                                                continue
                                            lid = our_ln.get('line_id') or our_ln.get('line_key') or ''
                                            matched = None
                                            for idx, exist_ln in enumerate(latest_bom):
                                                ek = exist_ln.get('line_id') or exist_ln.get('line_key') or ''
                                                if lid and ek and str(lid) == str(ek):
                                                    matched = idx
                                                    break
                                                if _same_dataset_and_item(our_ln, latest_bom[idx]):
                                                    matched = idx
                                                    break
                                            if matched is not None:
                                                try:
                                                    if 'unit_price' in our_ln:
                                                        latest_bom[matched]['unit_price'] = our_ln['unit_price']
                                                    if 'price_per_kg' in our_ln:
                                                        latest_bom[matched]['price_per_kg'] = our_ln['price_per_kg']
                                                    if 'weight_kg' in our_ln:
                                                        latest_bom[matched]['weight_kg'] = our_ln['weight_kg']
                                                except Exception:
                                                    pass
                                        try:
                                            ok = update_archive_bom_safely(latest.id, latest_bom, new_price, attempts=1, force_set=arch_force_set)
                                            if ok:
                                                retry_ok = True
                                                try:
                                                    import os, datetime
                                                    log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                                                    debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                                                    with open(debug_file, 'a', encoding='utf-8') as f:
                                                        f.write(f"{now_utc_plus_0330().isoformat()} arch={arch.id} final_retry_ok attempt={attempt+1}\n")
                                                except Exception:
                                                    pass
                                                updated_count += 1
                                                break
                                        except Exception:
                                            try:
                                                db.session.rollback()
                                            except Exception:
                                                pass
                                    except Exception:
                                        try:
                                            db.session.rollback()
                                        except Exception:
                                            pass
                                if not retry_ok:
                                    try:
                                        import os, datetime
                                        log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                                        debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                                        with open(debug_file, 'a', encoding='utf-8') as f:
                                            f.write(f"{now_utc_plus_0330().isoformat()} arch={arch.id} final_skip_update concurrent_change_detected\n")
                                    except Exception:
                                        pass
                                    continue
                        except Exception:
                            pass

                        try:
                            ok = update_archive_bom_safely(arch.id, bom, new_price, attempts=3, force_set=arch_force_set)
                            if ok:
                                try:
                                    latest_check = db.session.get(CustomProductArchive, arch.id)
                                    import os, datetime
                                    log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                                    debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                                    with open(debug_file, 'a', encoding='utf-8') as f:
                                        f.write(f"{now_utc_plus_0330().isoformat()} arch={arch.id} final_post_commit_check final_price={latest_check.final_price} bom_snapshot={latest_check.bom_json}\n")
                                except Exception:
                                    pass
                                updated_count += 1
                        except Exception:
                            try:
                                db.session.rollback()
                            except Exception:
                                pass
                    except Exception:
                        try:
                            db.session.rollback()
                        except Exception:
                            pass
                        continue
            except Exception:
                try:
                    db.session.rollback()
                except Exception:
                    pass
                continue
    except Exception:
        pass

    # Final verification pass: attempt one more time to persist dataset-derived prices
    try:
        from core.admin_service import load_table
        from core.custom_product_pricing import _find_row, _row_price_per_kg_from_dataset, compute_pricing
        for arch in CustomProductArchive.query.all():
            try:
                bom = arch.bom_json or []
                if not isinstance(bom, list) or not bom:
                    continue
                changed = False
                arch_force_set = {}
                for ln in bom:
                    if not isinstance(ln, dict):
                        continue
                    if str(ln.get('dataset_key') or '') != str(dataset_key):
                        continue
                    if _line_matches_normalized(ln, normalized):
                        try:
                            df, meta = load_table(dataset_key)
                            if df is None or meta is None:
                                continue
                            lk = ln.get('item_key') or ln.get('item_name') or ln.get('name') or ''
                            row = _find_row(df, meta, lk, ln.get("item_name"))
                            if not row:
                                continue
                            ds_price = float(_row_price_per_kg_from_dataset(row, meta) or 0.0)
                            if ds_price and float(ln.get('price_per_kg') or 0.0) != float(ds_price):
                                ln['price_per_kg'] = float(ds_price)
                                ln['unit_price'] = float(ds_price)
                                try:
                                    lk_norm = norm_item_key(lk)
                                    if lk_norm:
                                        arch_force_set[lk_norm] = float(ds_price)
                                except Exception:
                                    pass
                                changed = True
                        except Exception:
                            continue
                if changed:
                    try:
                        # attempt to merge and commit with retries
                        import json as _json
                        original_bom_serialized = _json.dumps(bom, sort_keys=True, ensure_ascii=False)
                        current = db.session.get(CustomProductArchive, arch.id)
                        current_bom_serialized = _json.dumps(current.bom_json or [], sort_keys=True, ensure_ascii=False)
                        if current_bom_serialized != original_bom_serialized:
                            retry_ok = False
                            for attempt in range(3):
                                try:
                                    latest = db.session.get(CustomProductArchive, arch.id)
                                    latest_bom = latest.bom_json or []
                                    for our_ln in bom:
                                        if not isinstance(our_ln, dict):
                                            continue
                                        lid = our_ln.get('line_id') or our_ln.get('line_key') or ''
                                        matched = None
                                        for idx, exist_ln in enumerate(latest_bom):
                                            ek = exist_ln.get('line_id') or exist_ln.get('line_key') or ''
                                            if lid and ek and str(lid) == str(ek):
                                                matched = idx
                                                break
                                            if _same_dataset_and_item(our_ln, latest_bom[idx]):
                                                matched = idx
                                                break
                                        if matched is not None:
                                            try:
                                                if 'unit_price' in our_ln:
                                                    latest_bom[matched]['unit_price'] = our_ln['unit_price']
                                                if 'price_per_kg' in our_ln:
                                                    latest_bom[matched]['price_per_kg'] = our_ln['price_per_kg']
                                            except Exception:
                                                pass
                                    # use safe updater for verification commit
                                    ok = update_archive_bom_safely(latest.id, latest_bom, compute_pricing(bom_lines=latest_bom, settings=CustomProductSettings(), include_galvanize=False, overhead_percent=0).get('totals', {}).get('grand_total') or 0, attempts=1, force_set=arch_force_set)
                                    if ok:
                                        retry_ok = True
                                        updated_count += 1
                                        break
                                    # else continue to next attempt (will retry loop)
                                except Exception:
                                    try:
                                        db.session.rollback()
                                    except Exception:
                                        pass
                            if not retry_ok:
                                try:
                                    import os, datetime
                                    log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                                    debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                                    with open(debug_file, 'a', encoding='utf-8') as f:
                                        f.write(f"{now_utc_plus_0330().isoformat()} arch={arch.id} verification_skip_update concurrent_change_detected\n")
                                except Exception:
                                    pass
                                continue
                        else:
                            new_calculated = float(compute_pricing(bom_lines=bom, settings=CustomProductSettings(), include_galvanize=False, overhead_percent=0).get('totals', {}).get('grand_total') or 0)
                            ok = update_archive_bom_safely(arch.id, bom, new_calculated, attempts=3, force_set=arch_force_set)
                            if ok:
                                try:
                                    latest_check = db.session.get(CustomProductArchive, arch.id)
                                    import os, datetime
                                    log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                                    debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                                    with open(debug_file, 'a', encoding='utf-8') as f:
                                        f.write(f"{now_utc_plus_0330().isoformat()} arch={arch.id} verification_post_commit_check final_price={latest_check.final_price} bom_snapshot={latest_check.bom_json}\n")
                                except Exception:
                                    pass
                                updated_count += 1
                            else:
                                try:
                                    import os, datetime
                                    log_dir = os.path.join(os.path.dirname(__file__), '..', 'logs')
                                    debug_file = os.path.join(log_dir, 'archive_recompute_debug.log')
                                    with open(debug_file, 'a', encoding='utf-8') as f:
                                        f.write(f"{now_utc_plus_0330().isoformat()} arch={arch.id} verification_post_commit_failed\n")
                                except Exception:
                                    pass
                                continue
                    except Exception:
                        try:
                            db.session.rollback()
                        except Exception:
                            pass
                        continue
            except Exception:
                try:
                    db.session.rollback()
                except Exception:
                    pass
                continue
    except Exception:
        pass

    return updated_count


# ================================
# Draft Service
# ================================

def create_draft(
    draft_name: str,
    draft_desc: str,
    group_slug: Optional[str],
    subcategory_slug: Optional[str],
    bom_json: Dict[str, Any],
    overhead_percent: float = 0.0,
    include_galvanize: bool = False,
) -> CustomProductDraft:
    """
    ایجاد درفت جدید
    """
    user_id = None
    try:
        if current_user and getattr(current_user, "is_authenticated", False):
            user_id = getattr(current_user, "id", None)
    except Exception:
        pass

    if not user_id:
        raise ValueError("User not authenticated")

    draft = CustomProductDraft(
        draft_name=draft_name,
        draft_desc=draft_desc,
        group_slug=group_slug,
        subcategory_slug=subcategory_slug,
        bom_json=bom_json,
        overhead_percent=overhead_percent,
        include_galvanize=include_galvanize,
        created_by_user_id=user_id,
    )
    db.session.add(draft)
    db.session.commit()
    return draft


def get_draft(draft_id: int) -> Optional[CustomProductDraft]:
    """
    دریافت یک درفت
    """
    return db.session.get(CustomProductDraft, draft_id)


def get_my_drafts(limit: int = 50) -> List[CustomProductDraft]:
    """
    دریافت تمام درفت‌های کاربر فعلی
    """
    user_id = None
    try:
        if current_user and getattr(current_user, "is_authenticated", False):
            user_id = getattr(current_user, "id", None)
    except Exception:
        pass

    if not user_id:
        return []

    return CustomProductDraft.query.filter_by(
        created_by_user_id=user_id
    ).order_by(CustomProductDraft.updated_at.desc()).limit(limit).all()


def update_draft(
    draft_id: int,
    draft_name: Optional[str] = None,
    draft_desc: Optional[str] = None,
    bom_json: Optional[Dict[str, Any]] = None,
    overhead_percent: Optional[float] = None,
    include_galvanize: Optional[bool] = None,
) -> Optional[CustomProductDraft]:
    """
    بروزرسانی درفت
    """
    draft = db.session.get(CustomProductDraft, draft_id)
    if not draft:
        return None

    if draft_name is not None:
        draft.draft_name = draft_name
    if draft_desc is not None:
        draft.draft_desc = draft_desc
    if bom_json is not None:
        draft.bom_json = bom_json
    if overhead_percent is not None:
        draft.overhead_percent = overhead_percent
    if include_galvanize is not None:
        draft.include_galvanize = include_galvanize

    draft.updated_at = now_utc_plus_0330()
    db.session.commit()
    return draft


def delete_draft(draft_id: int) -> bool:
    """
    حذف درفت
    """
    try:
        draft = db.session.get(CustomProductDraft, draft_id)
        if draft:
            db.session.delete(draft)
            db.session.commit()
            return True
    except Exception:
        db.session.rollback()
    return False


def sync_supervisor_changes_to_user_archive(
    archive_id: int,
    *,
    customer_name: Optional[str],
    supervisor_id: Optional[int],
    margin_json: Optional[Dict[str, Any]],
    profit_total: Optional[float],
    weight_obligation: Optional[float],
    weight_obligation_markup: Optional[float],
    market_diff: Optional[float],
    dollar_rate: Optional[float],
    invoice_total: Optional[float],
) -> Optional[CustomProductArchive]:
    """
    Sync supervisor pricing fields into the user archive record.
    """
    arch = db.session.get(CustomProductArchive, archive_id)
    if not arch:
        return None

    arch.customer_name = customer_name
    arch.supervisor_id = supervisor_id
    arch.margin_json = margin_json or {}
    arch.profit_total = float(profit_total or 0.0)
    arch.weight_obligation = float(weight_obligation or 0.0)
    arch.weight_obligation_markup = float(weight_obligation_markup or 0.0)
    arch.market_diff = float(market_diff or 0.0)
    arch.dollar_rate = float(dollar_rate or 0.0)
    arch.invoice_total = float(invoice_total or 0.0)
    arch.status = "invoiced"

    # append a short note to product_desc (non-breaking)
    try:
        note = f"به‌روزرسانی توسط سرپرست {supervisor_id} برای مشتری {customer_name}"
        desc = (arch.product_desc or "").strip()
        if note not in desc:
            arch.product_desc = (desc + "\n" + note).strip() if desc else note
    except Exception:
        pass

    db.session.add(arch)
    db.session.commit()
    return arch
