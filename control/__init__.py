from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import Any, Dict, Optional, Tuple, Union

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    jsonify,
)


import core.control_service as svc


control_bp = Blueprint(
    "control",
    __name__,
    template_folder="../templates/control",
    static_folder="../static",
)

# ---------------------------------------------------------
# One-time DB init (process-wide, thread-safe)
# ---------------------------------------------------------
_DB_LOCK = threading.Lock()
_DB_READY = False


def _wants_json() -> bool:
    """
    تشخیص اینکه درخواست AJAX/JSON است یا نه.
    """
    best = request.accept_mimetypes.best or ""
    return (
        request.args.get("ajax") == "1"
        or request.headers.get("X-Requested-With") == "fetch"
        or best == "application/json"
    )


def _ensure_db_ready() -> None:
    """
    دیتابیس کنترل پروژه باید یکبار ساخته/آپدیت شود.
    """
    global _DB_READY
    if _DB_READY:
        return

    with _DB_LOCK:
        if _DB_READY:
            return

        if not hasattr(svc, "init_db"):
            raise RuntimeError(
                "core.control_service.init_db پیدا نشد. "
                "فایل core/control_service.py را چک کن که تابع init_db() داخلش باشد و import درست باشد."
            )

        svc.init_db()

        if hasattr(svc, "seed_defaults"):
            svc.seed_defaults()

        _DB_READY = True


@control_bp.before_request
def _boot():
    try:
        _ensure_db_ready()
    except Exception as e:
        if _wants_json():
            return jsonify({"ok": False, "error": f"CONTROL DB INIT ERROR: {e}"}), 500
        return f"CONTROL DB INIT ERROR: {e}", 500


# ---------------------------------------------------------
# Guard
# ---------------------------------------------------------
def _require_pmo() -> Tuple[bool, Any]:
    """
    خروجی:
      - (True, None) اگر مجاز بود
      - (False, response) اگر نبود
    """
    if "user" not in session:
        if _wants_json():
            return False, (jsonify({"ok": False, "error": "unauthorized"}), 401)
        return False, redirect(url_for("login"))

    if session.get("role") != "project_control":
        if _wants_json():
            return False, (jsonify({"ok": False, "error": "forbidden"}), 403)
        flash("دسترسی غیرمجاز.", "danger")
        return False, redirect(url_for("login"))

    return True, None


# ---------------------------------------------------------
# Jinja-safe schedule wrapper (fixes ph.items collision)
# ---------------------------------------------------------
def _schedule_for_view(schedule: Dict[str, Any]) -> SimpleNamespace:
    """
    اگر ph یک dict باشد، در Jinja وقتی می‌نویسی ph.items ممکن است به متد dict.items برخورد کند.
    اینجا by_phase[code] را SimpleNamespace می‌کنیم تا ph.items همان لیست باشد.
    """
    by_phase = schedule.get("by_phase") or {}

    def _phase_ns(ph: Dict[str, Any]) -> SimpleNamespace:
        ph = ph or {}
        # مهم: items همیشه attribute واقعی باشد
        base = {
            "items": ph.get("items", []) or [],
            "total_min": ph.get("total_min", 0) or 0,
            "work_days": ph.get("work_days", 0) or 0,
        }
        # بقیه کلیدها هم اگر داری اضافه می‌کنیم
        for k, v in ph.items():
            if k not in base:
                base[k] = v
        return SimpleNamespace(**base)

    by_phase_ns = {str(code): _phase_ns(ph or {}) for code, ph in by_phase.items()}

    merged = dict(schedule)
    merged["by_phase"] = by_phase_ns
    return SimpleNamespace(**merged)


# ---------------------------------------------------------
# Helpers for phase/item detection (robust)
# ---------------------------------------------------------
def _item_get(it: Any, key: str, default: Any = None) -> Any:
    if isinstance(it, dict):
        return it.get(key, default)
    return getattr(it, key, default)


def _find_phase_code_for_item(product_id: int, item_id: int) -> Optional[str]:
    """
    اگر phase_code در فرم نیامده باشد، از schedule تشخیص می‌دهیم این item در کدام فاز است.
    """
    sch = svc.calc_product_schedule(product_id)
    by = sch.get("by_phase") or {}
    for code, ph in by.items():
        items = (ph or {}).get("items", []) or []
        for it in items:
            try:
                if int(_item_get(it, "id", -1)) == int(item_id):
                    return str(code)
            except Exception:
                continue
    return None


# ---------------------------------------------------------
# JSON payloads
# ---------------------------------------------------------
def _json_product_payload(product_id: int, msg: str, ok: bool, http_ok: int = 200, http_bad: int = 400):
    """
    برای phase0/1/2 بهتر است کل schedule و product برگردد.
    """
    try:
        p = svc.get_product(product_id)
        sch = svc.calc_product_schedule(product_id) if p else {}
    except Exception as e:
        return jsonify({"ok": False, "msg": f"خطا در ساخت payload: {e}"}), 500

    payload = {
        "ok": bool(ok),
        "msg": msg,
        "product": p,
        "schedule": sch,
    }
    return (jsonify(payload), http_ok) if ok else (jsonify(payload), http_bad)


def _json_phase_payload(product_id: int, phase_code: str, msg: str, ok: bool, http_ok: int = 200, http_bad: int = 400):
    """
    برای prod add/move/delete/galv: فقط همان فاز + summary
    """
    try:
        sch = svc.calc_product_schedule(product_id)
        ph = (sch.get("by_phase") or {}).get(str(phase_code), {}) or {}
        items = ph.get("items", []) or []
        payload = {
            "ok": bool(ok),
            "msg": msg,
            "phase_code": str(phase_code),
            "items": items,
            "phase": {
                "total_min": float(ph.get("total_min") or 0),
                "work_days": int(ph.get("work_days") or 0),
            },
            "summary": {
                "prod_total_min": float(sch.get("prod_total_min") or 0),
                "prod_work_days": int(sch.get("prod_work_days") or 0),
                "prod_end": sch.get("prod_end") or "",
                "prod_start": sch.get("prod_start") or "",
                "late": bool(sch.get("late")),
                "end_date": sch.get("end_date") or "",
            },
        }
    except Exception as e:
        return jsonify({"ok": False, "msg": f"خطا در محاسبه schedule: {e}"}), 500

    return (jsonify(payload), http_ok) if ok else (jsonify(payload), http_bad)


# ---------------------------------------------------------
# Home Dashboard (orders)
# ---------------------------------------------------------
@control_bp.route("/", methods=["GET"])
def home():
    ok, resp = _require_pmo()
    if not ok:
        return resp

    q = (request.args.get("q") or "").strip()
    orders = svc.list_orders(q)
    return render_template("home.html", orders=orders, q=q)


# ---------------------------------------------------------
# Create new Order
# ---------------------------------------------------------
@control_bp.route("/order/new", methods=["GET", "POST"])
def order_new():
    ok, resp = _require_pmo()
    if not ok:
        return resp

    draft_from_session = session.pop("draft_order_new", None)

    if request.method == "POST":
        order_code = (request.form.get("order_code") or "").strip()
        start_date = (request.form.get("start_date") or "").strip()

        # سازگاری با اسم‌های مختلف template
        delivery_date = (request.form.get("delivery_date") or request.form.get("due_date") or "").strip()
        duration_days = (request.form.get("duration_days") or "").strip()

        names = request.form.getlist("product_name[]")
        codes = request.form.getlist("product_code[]")
        qtys = request.form.getlist("qty[]")
        p_starts = request.form.getlist("p_start[]")

        p_ends = request.form.getlist("p_end[]")
        if not p_ends:
            p_ends = request.form.getlist("p_due[]")

        p_durs = request.form.getlist("p_dur[]")

        products = []
        max_len = max(len(names), len(codes), len(qtys), len(p_starts), len(p_ends), len(p_durs), 0)

        for i in range(max_len):
            nm = (names[i] if i < len(names) else "") or ""
            cd = (codes[i] if i < len(codes) else "") or ""
            if nm.strip() == "" and cd.strip() == "":
                continue

            products.append({
                "product_name": nm,
                "product_code": cd,
                "qty": qtys[i] if i < len(qtys) else "",
                "start_date": p_starts[i] if i < len(p_starts) else "",
                "end_date": p_ends[i] if i < len(p_ends) else "",
                "duration_days": p_durs[i] if i < len(p_durs) else "",
            })

        draft = {
            "order_code": order_code,
            "start_date": start_date,
            "delivery_date": delivery_date,
            "duration_days": duration_days,
            "products": products,
        }

        try:
            ok2, msg = svc.create_order(order_code, start_date, delivery_date, duration_days, products)
        except Exception as e:
            ok2, msg = False, f"خطای دیتابیس/منطق: {e}"

        if ok2:
            if _wants_json():
                return jsonify({"ok": True, "msg": msg, "order_code": order_code})
            flash(msg, "success")
            return redirect(url_for("control.order_detail", order_code=order_code))

        if _wants_json():
            return jsonify({"ok": False, "msg": msg, "draft": draft}), 400

        flash(msg, "danger")
        return render_template("order_new.html", draft=draft)

    return render_template("order_new.html", draft=draft_from_session)


# ---------------------------------------------------------
# Order detail
# ---------------------------------------------------------
@control_bp.route("/orders/<order_code>", methods=["GET"])
def order_detail(order_code: str):
    ok, resp = _require_pmo()
    if not ok:
        return resp

    order = svc.get_order(order_code)
    if not order:
        if _wants_json():
            return jsonify({"ok": False, "msg": "سفارش یافت نشد."}), 404
        flash("سفارش یافت نشد.", "danger")
        return redirect(url_for("control.home"))

    return render_template("order_detail.html", order=order)


# ---------------------------------------------------------
# Product planning page
# ---------------------------------------------------------
@control_bp.route("/products/<int:product_id>", methods=["GET"])
def product_plan(product_id: int):
    ok, resp = _require_pmo()
    if not ok:
        return resp

    p = svc.get_product(product_id)
    if not p:
        if _wants_json():
            return jsonify({"ok": False, "msg": "محصول یافت نشد."}), 404
        flash("محصول یافت نشد.", "danger")
        return redirect(url_for("control.home"))

    schedule = svc.calc_product_schedule(product_id)
    schedule_view = _schedule_for_view(schedule)  # ✅ fix Jinja ph.items collision

    # بلاک‌های فاز تولید
    phase_blocks = []
    for code, title, needs_ds in [
        ("31", "جوشکاری 1", True),
        ("32", "جوشکاری 2- کلاف کردن", False),
        ("33", "سندبلاست", False),
        ("34", "گالوانیزه", False),
        ("35", "لیزر", False),
        ("36", "مونتاژ", True),
        ("37", "رنگ", False),
    ]:
        phase_blocks.append({
            "phase_code": code,
            "title": title,
            "needs_dataset": needs_ds,
            "datasets": svc.list_datasets_for_phase(code),
        })

    # وضعیت گالوانیزه
    ph34 = (schedule.get("by_phase") or {}).get("34", {}) or {}
    galv_on = bool((ph34.get("items") or []))

    # draftها برای حفظ فیلدها بعد از خطا
    draft_phase0 = session.pop("draft_phase0", None)
    draft_phase1 = session.pop("draft_phase1", None)
    draft_phase2 = session.pop("draft_phase2", None)

    return render_template(
        "product_plan.html",
        p=p,
        schedule=schedule_view,  # ✅ template همان schedule.* قبلی را می‌بیند
        phase_blocks=phase_blocks,
        galv_on=galv_on,
        draft_phase0=draft_phase0,
        draft_phase1=draft_phase1,
        draft_phase2=draft_phase2,
    )


# ---------------------------------------------------------
# Phase 0 update (AJAX-ready)
# ---------------------------------------------------------
@control_bp.route("/products/<int:product_id>/phase0", methods=["POST"])
def product_phase0(product_id: int):
    ok, resp = _require_pmo()
    if not ok:
        return resp

    form = dict(request.form)
    try:
        ok2, msg = svc.update_product_phase0(product_id, form)
    except Exception as e:
        ok2, msg = False, f"خطا: {e}"

    if _wants_json():
        return _json_product_payload(product_id, msg, ok2)

    if ok2:
        sch = svc.calc_product_schedule(product_id)
        flash("⚠️ زمان‌بندی از پایان محصول عبور کرده است." if sch.get("late") else msg,
              "danger" if sch.get("late") else "success")
        return redirect(url_for("control.product_plan", product_id=product_id))

    session["draft_phase0"] = form
    flash(msg, "danger")
    return redirect(url_for("control.product_plan", product_id=product_id))


# ---------------------------------------------------------
# Phase 1 / 2 update (AJAX-ready)
# ---------------------------------------------------------
@control_bp.route("/products/<int:product_id>/phase1", methods=["POST"])
def product_phase1(product_id: int):
    ok, resp = _require_pmo()
    if not ok:
        return resp

    form = dict(request.form)
    try:
        ok2, msg = svc.update_phase12(product_id, 1, form.get("phase1_start", ""), form.get("phase1_days"))
    except Exception as e:
        ok2, msg = False, f"خطا: {e}"

    if _wants_json():
        return _json_product_payload(product_id, msg, ok2)

    if not ok2:
        session["draft_phase1"] = form

    flash(msg, "success" if ok2 else "danger")

    sch = svc.calc_product_schedule(product_id)
    if sch.get("late"):
        flash("⚠️ زمان‌بندی از پایان محصول عبور کرده است.", "danger")

    return redirect(url_for("control.product_plan", product_id=product_id))


@control_bp.route("/products/<int:product_id>/phase2", methods=["POST"])
def product_phase2(product_id: int):
    ok, resp = _require_pmo()
    if not ok:
        return resp

    form = dict(request.form)
    try:
        ok2, msg = svc.update_phase12(product_id, 2, form.get("phase2_start", ""), form.get("phase2_days"))
    except Exception as e:
        ok2, msg = False, f"خطا: {e}"

    if _wants_json():
        return _json_product_payload(product_id, msg, ok2)

    if not ok2:
        session["draft_phase2"] = form

    flash(msg, "success" if ok2 else "danger")

    sch = svc.calc_product_schedule(product_id)
    if sch.get("late"):
        flash("⚠️ زمان‌بندی از پایان محصول عبور کرده است.", "danger")

    return redirect(url_for("control.product_plan", product_id=product_id))


# ---------------------------------------------------------
# Production items (AJAX-ready)
# ---------------------------------------------------------
@control_bp.route("/products/<int:product_id>/prod/add", methods=["POST"])
def prod_add(product_id: int):
    ok, resp = _require_pmo()
    if not ok:
        return resp

    phase_code = (request.form.get("phase_code") or "").strip()
    dataset_id = (request.form.get("dataset_id") or "").strip()
    operation_id = (request.form.get("operation_id") or "").strip()

    if not phase_code or not operation_id:
        if _wants_json():
            return jsonify({"ok": False, "msg": "داده‌های ارسالی ناقص است."}), 400
        flash("داده‌های ارسالی ناقص است.", "danger")
        return redirect(url_for("control.product_plan", product_id=product_id))

    ds = int(dataset_id) if dataset_id else None

    try:
        ok2, msg = svc.add_production_item(product_id, phase_code, int(operation_id), ds)
    except Exception as e:
        ok2, msg = False, f"خطا: {e}"

    if _wants_json():
        return _json_phase_payload(product_id, phase_code, msg, ok2)

    flash(msg, "success" if ok2 else "danger")
    sch = svc.calc_product_schedule(product_id)
    if sch.get("late"):
        flash("⚠️ زمان‌بندی از پایان محصول عبور کرده است.", "danger")
    return redirect(url_for("control.product_plan", product_id=product_id))


@control_bp.route("/products/<int:product_id>/prod/<int:item_id>/delete", methods=["POST"])
def prod_delete(product_id: int, item_id: int):
    ok, resp = _require_pmo()
    if not ok:
        return resp

    # اگر phase_code نیامد، خودمان پیدا می‌کنیم
    phase_code = (request.form.get("phase_code") or "").strip()
    if not phase_code:
        phase_code = _find_phase_code_for_item(product_id, item_id) or ""

    if not phase_code:
        if _wants_json():
            return jsonify({"ok": False, "msg": "phase_code قابل تشخیص نیست."}), 400
        flash("phase_code قابل تشخیص نیست.", "danger")
        return redirect(url_for("control.product_plan", product_id=product_id))

    try:
        ok2, msg = svc.delete_production_item(product_id, item_id)
    except Exception as e:
        ok2, msg = False, f"خطا: {e}"

    if _wants_json():
        return _json_phase_payload(product_id, phase_code, msg, ok2)

    flash(msg, "success" if ok2 else "danger")
    sch = svc.calc_product_schedule(product_id)
    if sch.get("late"):
        flash("⚠️ زمان‌بندی از پایان محصول عبور کرده است.", "danger")
    return redirect(url_for("control.product_plan", product_id=product_id))


@control_bp.route("/products/<int:product_id>/prod/<int:item_id>/move", methods=["POST"])
def prod_move(product_id: int, item_id: int):
    ok, resp = _require_pmo()
    if not ok:
        return resp

    direction = (request.form.get("direction") or "up").strip().lower()

    # اگر phase_code نیامد، خودمان پیدا می‌کنیم
    phase_code = (request.form.get("phase_code") or "").strip()
    if not phase_code:
        phase_code = _find_phase_code_for_item(product_id, item_id) or ""

    if not phase_code:
        if _wants_json():
            return jsonify({"ok": False, "msg": "phase_code قابل تشخیص نیست."}), 400
        flash("phase_code قابل تشخیص نیست.", "danger")
        return redirect(url_for("control.product_plan", product_id=product_id))

    try:
        ok2, msg = svc.move_production_item(product_id, item_id, direction)
    except Exception as e:
        ok2, msg = False, f"خطا: {e}"

    if _wants_json():
        return _json_phase_payload(product_id, phase_code, msg, ok2)

    flash(msg, "success" if ok2 else "danger")
    return redirect(url_for("control.product_plan", product_id=product_id))


# ---------------------------------------------------------
# Galvanize toggle (AJAX-ready)
# ---------------------------------------------------------
@control_bp.route("/products/<int:product_id>/galv", methods=["POST"])
def galv_toggle(product_id: int):
    ok, resp = _require_pmo()
    if not ok:
        return resp

    enabled = (request.form.get("enabled") or "0") == "1"

    try:
        ok2, msg = svc.set_galvanize_enabled(product_id, enabled)
    except Exception as e:
        ok2, msg = False, f"خطا: {e}"

    if _wants_json():
        return _json_phase_payload(product_id, "34", msg, ok2)

    flash(msg, "success" if ok2 else "danger")
    sch = svc.calc_product_schedule(product_id)
    if sch.get("late"):
        flash("⚠️ زمان‌بندی از پایان محصول عبور کرده است.", "danger")
    return redirect(url_for("control.product_plan", product_id=product_id))


# ---------------------------------------------------------
# API for operations dropdown
# ---------------------------------------------------------
@control_bp.route("/api/operations", methods=["GET"])
def api_operations():
    ok, resp = _require_pmo()
    if not ok:
        return resp

    dataset_id = (request.args.get("dataset_id") or "").strip()
    phase_code = (request.args.get("phase_code") or "").strip()

    try:
        if dataset_id:
            ops = svc.list_operations_for_dataset(int(dataset_id))
            return jsonify({"ok": True, "ops": ops})

        if phase_code:
            dss = svc.list_datasets_for_phase(phase_code)
            if not dss:
                return jsonify({"ok": True, "ops": []})
            ops = svc.list_operations_for_dataset(int(dss[0]["id"]))
            return jsonify({"ok": True, "ops": ops})

        return jsonify({"ok": True, "ops": []})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e), "ops": []}), 500


# ---------------------------------------------------------
# Operations library UI + CRUD
# ---------------------------------------------------------
@control_bp.route("/ops", methods=["GET"])
def ops_library():
    ok, resp = _require_pmo()
    if not ok:
        return resp

    lib = svc.list_library()
    return render_template("ops_library.html", lib=lib)


@control_bp.route("/ops/category/add", methods=["POST"])
def ops_cat_add():
    ok, resp = _require_pmo()
    if not ok:
        return resp

    ok2, msg = svc.add_category(request.form.get("name", ""))
    if _wants_json():
        return (jsonify({"ok": ok2, "msg": msg}), 200 if ok2 else 400)
    flash(msg, "success" if ok2 else "danger")
    return redirect(url_for("control.ops_library"))


@control_bp.route("/ops/category/rename", methods=["POST"])
def ops_cat_rename():
    ok, resp = _require_pmo()
    if not ok:
        return resp

    ok2, msg = svc.rename_category(int(request.form.get("cat_id", 0)), request.form.get("new_name", ""))
    if _wants_json():
        return (jsonify({"ok": ok2, "msg": msg}), 200 if ok2 else 400)
    flash(msg, "success" if ok2 else "danger")
    return redirect(url_for("control.ops_library"))


@control_bp.route("/ops/category/delete", methods=["POST"])
def ops_cat_delete():
    ok, resp = _require_pmo()
    if not ok:
        return resp

    ok2, msg = svc.delete_category(int(request.form.get("cat_id", 0)))
    if _wants_json():
        return (jsonify({"ok": ok2, "msg": msg}), 200 if ok2 else 400)
    flash(msg, "success" if ok2 else "danger")
    return redirect(url_for("control.ops_library"))


@control_bp.route("/ops/dataset/add", methods=["POST"])
def ops_ds_add():
    ok, resp = _require_pmo()
    if not ok:
        return resp

    ok2, msg = svc.add_dataset(int(request.form.get("cat_id", 0)), request.form.get("name", ""))
    if _wants_json():
        return (jsonify({"ok": ok2, "msg": msg}), 200 if ok2 else 400)
    flash(msg, "success" if ok2 else "danger")
    return redirect(url_for("control.ops_library"))


@control_bp.route("/ops/dataset/rename", methods=["POST"])
def ops_ds_rename():
    ok, resp = _require_pmo()
    if not ok:
        return resp

    ok2, msg = svc.rename_dataset(int(request.form.get("ds_id", 0)), request.form.get("new_name", ""))
    if _wants_json():
        return (jsonify({"ok": ok2, "msg": msg}), 200 if ok2 else 400)
    flash(msg, "success" if ok2 else "danger")
    return redirect(url_for("control.ops_library"))


@control_bp.route("/ops/dataset/delete", methods=["POST"])
def ops_ds_delete():
    ok, resp = _require_pmo()
    if not ok:
        return resp

    ok2, msg = svc.delete_dataset(int(request.form.get("ds_id", 0)))
    if _wants_json():
        return (jsonify({"ok": ok2, "msg": msg}), 200 if ok2 else 400)
    flash(msg, "success" if ok2 else "danger")
    return redirect(url_for("control.ops_library"))


@control_bp.route("/ops/op/add", methods=["POST"])
def ops_op_add():
    ok, resp = _require_pmo()
    if not ok:
        return resp

    ds_id = int(request.form.get("dataset_id", 0))
    payload = {
        "op_name": request.form.get("op_name", ""),
        "op_desc": request.form.get("op_desc", ""),
        "duration_min": request.form.get("duration_min", ""),
        "operators_count": request.form.get("operators_count", ""),
        "notes": request.form.get("notes", ""),
    }
    ok2, msg = svc.add_operation(ds_id, payload)
    if _wants_json():
        return (jsonify({"ok": ok2, "msg": msg}), 200 if ok2 else 400)
    flash(msg, "success" if ok2 else "danger")
    return redirect(url_for("control.ops_library"))


@control_bp.route("/ops/op/update", methods=["POST"])
def ops_op_update():
    ok, resp = _require_pmo()
    if not ok:
        return resp

    op_id = int(request.form.get("op_id", 0))
    payload = {
        "op_name": request.form.get("op_name", ""),
        "op_desc": request.form.get("op_desc", ""),
        "duration_min": request.form.get("duration_min", ""),
        "operators_count": request.form.get("operators_count", ""),
        "notes": request.form.get("notes", ""),
    }
    ok2, msg = svc.update_operation(op_id, payload)
    if _wants_json():
        return (jsonify({"ok": ok2, "msg": msg}), 200 if ok2 else 400)
    flash(msg, "success" if ok2 else "danger")
    return redirect(url_for("control.ops_library"))


@control_bp.route("/ops/op/delete", methods=["POST"])
def ops_op_delete():
    ok, resp = _require_pmo()
    if not ok:
        return resp

    op_id = int(request.form.get("op_id", 0))
    ok2, msg = svc.delete_operation(op_id)
    if _wants_json():
        return (jsonify({"ok": ok2, "msg": msg}), 200 if ok2 else 400)
    flash(msg, "success" if ok2 else "danger")
    return redirect(url_for("control.ops_library"))
