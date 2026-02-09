# user/__init__.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import base64
from typing import Any, Dict, List, Optional, Tuple

from flask import (
    Blueprint,
    render_template,
    session,
    redirect,
    url_for,
    flash,
    request,
    jsonify,
)
from flask_login import current_user

from core.models import User
from core.admin_service import FILES, get_dataset_items_for_api

from core.user_service import (
    get_main_categories,
    get_group_with_subcategories,
    get_subcategories_for_group,
    get_user_item_detail,
    # sheet catalog (excel fallback)
    search_sheet_options,
    # computed payload (DB pricing engine)
    get_custom_product_lines,
    # settings (per user)
    get_custom_pricing_settings,
    set_custom_pricing_settings,
)

from core.custom_product_db_service import (
    update_product_info,
    replace_product_lines,
    list_attachments,
    delete_attachment,
    add_attachments,
    set_primary_attachment,
)

user_bp = Blueprint("user", __name__)


# ================================
# Auth helpers
# ================================
def _is_logged_in() -> bool:
    # prefer Flask-Login, fallback to session
    try:
        if current_user and getattr(current_user, "is_authenticated", False):
            return True
    except Exception:
        pass
    return bool(session.get("user"))


def require_login():
    if not _is_logged_in():
        flash("لطفاً ابتدا وارد سامانه شوید.", "warning")
        return redirect(url_for("login"))
    return None


def require_login_json():
    if not _is_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401
    return None


def _current_user_id_safe() -> Optional[int]:
    # Flask-Login
    try:
        if current_user and getattr(current_user, "is_authenticated", False):
            uid = getattr(current_user, "id", None)
            return int(uid) if uid is not None else None
    except Exception:
        pass

    # fallback: session username
    try:
        uname = (session.get("user") or "").strip()
        if uname:
            u = User.query.filter_by(username=uname).first()
            if u:
                return int(u.id)
    except Exception:
        pass

    return None


def _requested_owner_uid_arg() -> Optional[int]:
    raw = (request.args.get("owner_uid") or "").strip()
    if not raw:
        return None
    try:
        owner_uid = int(raw)
        return owner_uid if owner_uid > 0 else None
    except Exception:
        return None


def _safe_str(x: Any) -> str:
    return "" if x is None else str(x).strip()


def _safe_float(x: Any, default: float = 0.0) -> float:
    try:
        v = float(x)
        if v != v:  # NaN
            return default
        return v
    except Exception:
        return default


def _bool_from_form(v: Any) -> bool:
    s = _safe_str(v).lower()
    return s in ("1", "true", "yes", "on", "checked")


def _attach_primary_image_base64(item: Any) -> None:
    raw = getattr(item, "primary_image_data", None)
    if not raw:
        setattr(item, "primary_image_base64", None)
        return
    try:
        if isinstance(raw, (bytes, bytearray, memoryview)):
            b = bytes(raw)
            setattr(item, "primary_image_base64", base64.b64encode(b).decode("utf-8"))
            return
        if isinstance(raw, str):
            setattr(item, "primary_image_base64", raw)
            return
    except Exception:
        pass
    setattr(item, "primary_image_base64", None)


def _read_images_from_request(field_name: str = "product_images") -> List[Tuple[str, str, bytes]]:
    out: List[Tuple[str, str, bytes]] = []
    if not request.files:
        return out
    files = request.files.getlist(field_name) or []
    keep = []
    for f in files:
        if not f:
            continue
        fn = _safe_str(getattr(f, "filename", "")) or ""
        if not fn:
            continue
        keep.append(f)
    keep = keep[:10]

    for f in keep:
        try:
            filename = _safe_str(getattr(f, "filename", "")) or "image.bin"
            content_type = _safe_str(getattr(f, "mimetype", "")) or "application/octet-stream"
            data = f.read() or b""
            if not data:
                continue
            out.append((filename, content_type, data))
        except Exception:
            continue
    return out


def _replace_all_attachments(user_id: int, product_code: str, new_files: List[Tuple[str, str, bytes]], *, group_slug: Optional[str]) -> None:
    # delete existing
    cur = list_attachments(user_id, product_code, group_slug=group_slug, include_data_b64=False)
    if isinstance(cur, dict) and cur.get("ok"):
        for it in (cur.get("attachments") or []):
            try:
                aid = int(it.get("id"))
                delete_attachment(user_id, product_code, aid, group_slug=group_slug)
            except Exception:
                continue
    # add new
    if new_files:
        add_attachments(user_id, product_code, new_files, group_slug=group_slug)


def _add_attachments_keep_existing(user_id: int, product_code: str, new_files: List[Tuple[str, str, bytes]], *, group_slug: Optional[str]) -> Dict[str, Any]:
    if not new_files:
        return {"ok": True, "added": 0, "created_ids": []}
    try:
        return add_attachments(user_id, product_code, new_files, group_slug=group_slug)
    except Exception:
        return {"ok": False, "error": "add_failed", "created_ids": []}


def _coerce_binary_blob(raw: Any) -> Optional[bytes]:
    if raw is None:
        return None
    if isinstance(raw, (bytes, bytearray, memoryview)):
        b = bytes(raw)
        return b if b else None
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return None
        if s.startswith("data:") and "," in s:
            s = s.split(",", 1)[1]
        s = s.replace("\r", "").replace("\n", "").strip()
        try:
            b = base64.b64decode(s, validate=False)
            return b if b else None
        except Exception:
            try:
                b = s.encode("utf-8", errors="ignore")
                return b if b else None
            except Exception:
                return None
    return None


def _clone_attachments_between_products(source_product_id: int, target_product_id: int) -> None:
    if not source_product_id or not target_product_id:
        return

    from core.db import db
    from core.models import CustomProduct, CustomProductAttachment

    source_product = db.session.get(CustomProduct, int(source_product_id))
    target_product = db.session.get(CustomProduct, int(target_product_id))
    if (not source_product) or (not target_product):
        return

    source_rows = (
        CustomProductAttachment.query
        .filter_by(product_id=source_product.id)
        .order_by(CustomProductAttachment.sort_order.asc(), CustomProductAttachment.id.asc())
        .all()
    )

    target_rows = CustomProductAttachment.query.filter_by(product_id=target_product.id).all()
    for row in target_rows:
        db.session.delete(row)
    db.session.flush()

    source_primary_id = int(source_product.primary_attachment_id) if getattr(source_product, "primary_attachment_id", None) else None
    if source_primary_id is None:
        for row in source_rows:
            if bool(getattr(row, "is_primary", False)):
                source_primary_id = int(row.id)
                break

    first_new_id: Optional[int] = None
    mapped_primary_id: Optional[int] = None

    for idx, row in enumerate(source_rows, start=1):
        blob = _coerce_binary_blob(getattr(row, "data", None))
        if not blob:
            continue

        clone = CustomProductAttachment(
            product_id=target_product.id,
            filename=(getattr(row, "filename", None) or f"image_{idx}.jpg"),
            content_type=(getattr(row, "content_type", None) or "image/jpeg"),
            data=blob,
            sort_order=int(getattr(row, "sort_order", idx) or idx),
            is_primary=False,
        )
        db.session.add(clone)
        db.session.flush()

        new_id = int(clone.id)
        if first_new_id is None:
            first_new_id = new_id
        if source_primary_id is not None and int(row.id) == source_primary_id:
            mapped_primary_id = new_id

    if mapped_primary_id is None:
        mapped_primary_id = first_new_id

    cloned_rows = (
        CustomProductAttachment.query
        .filter_by(product_id=target_product.id)
        .order_by(CustomProductAttachment.sort_order.asc(), CustomProductAttachment.id.asc())
        .all()
    )
    for row in cloned_rows:
        row.is_primary = bool(mapped_primary_id is not None and int(row.id) == int(mapped_primary_id))
        db.session.add(row)

    target_product.primary_attachment_id = int(mapped_primary_id) if mapped_primary_id is not None else None
    db.session.add(target_product)


def _sync_archive_snapshot_product(
    *,
    archive_product_code: str,
    source_product_id: Optional[int],
    owner_uid: int,
    group_slug: Optional[str],
    subcategory_slug: Optional[str],
    product_name: str,
    product_desc: str,
    include_galvanize: bool,
    overhead_percent: Optional[float],
    bom_lines: List[Dict[str, Any]],
    fallback_primary_image: Optional[Tuple[str, str, bytes]] = None,
) -> Optional[int]:
    archive_code = (archive_product_code or "").strip()
    if not archive_code:
        return None

    from core.db import db
    from core.models import CustomProduct, CustomProductAttachment

    try:
        update_product_info(
            owner_uid,
            archive_code,
            name=product_name,
            description=product_desc,
            include_galvanize=include_galvanize,
            overhead_percent=overhead_percent,
            group_slug=group_slug,
            allow_non_owner=True,
        )
    except Exception:
        pass

    try:
        replace_product_lines(
            owner_uid,
            archive_code,
            bom_lines,
            group_slug=group_slug,
            allow_non_owner=True,
        )
    except Exception:
        pass

    snapshot = CustomProduct.query.filter_by(product_code=archive_code).first()
    if not snapshot:
        return None

    snapshot.group_slug = group_slug
    snapshot.subcategory_slug = subcategory_slug
    snapshot.name = product_name or snapshot.name or ""
    snapshot.description = product_desc or snapshot.description or ""
    db.session.add(snapshot)

    source_pid = int(source_product_id) if source_product_id else None
    if source_pid and int(snapshot.id) != source_pid:
        _clone_attachments_between_products(source_pid, int(snapshot.id))

    existing_count = CustomProductAttachment.query.filter_by(product_id=snapshot.id).count()
    if existing_count <= 0 and fallback_primary_image:
        filename, mime, raw = fallback_primary_image
        blob = _coerce_binary_blob(raw)
        if blob:
            att = CustomProductAttachment(
                product_id=snapshot.id,
                filename=(filename or "primary.jpg"),
                content_type=(mime or "image/jpeg"),
                data=blob,
                sort_order=1,
                is_primary=True,
            )
            db.session.add(att)
            db.session.flush()
            snapshot.primary_attachment_id = int(att.id)
            db.session.add(snapshot)

    db.session.flush()
    return int(snapshot.id)


def _ensure_archive_snapshot_product_id(
    archive_id: int,
    *,
    preferred_product_code: Optional[str],
) -> Optional[int]:
    from core.db import db
    from core.models import CustomProduct, CustomProductArchive, CustomProductAttachment

    arch = db.session.get(CustomProductArchive, int(archive_id))
    if not arch:
        return None

    snapshot_code = (_safe_str(preferred_product_code) or _safe_str(getattr(arch, "product_code", ""))).strip()
    if not snapshot_code:
        return int(arch.original_product_id) if getattr(arch, "original_product_id", None) else None

    snapshot = CustomProduct.query.filter_by(product_code=snapshot_code).first()
    source_product_id = int(arch.original_product_id) if getattr(arch, "original_product_id", None) else None
    owner_uid = (
        int(getattr(arch, "created_by_user_id", None))
        if getattr(arch, "created_by_user_id", None)
        else _current_user_id_safe()
    ) or 0

    if not snapshot:
        try:
            update_product_info(
                owner_uid,
                snapshot_code,
                name=(arch.product_name or ""),
                description=(arch.product_desc or ""),
                include_galvanize=False,
                overhead_percent=float(getattr(arch, "overhead_percent", 0.0) or 0.0),
                group_slug=arch.group_slug,
                allow_non_owner=True,
            )
        except Exception:
            pass
        snapshot = CustomProduct.query.filter_by(product_code=snapshot_code).first()
        if snapshot:
            snapshot.subcategory_slug = arch.subcategory_slug
            db.session.add(snapshot)
            try:
                replace_product_lines(
                    owner_uid,
                    snapshot_code,
                    (arch.bom_json or []),
                    group_slug=arch.group_slug,
                    allow_non_owner=True,
                )
            except Exception:
                pass

    if not snapshot:
        return source_product_id

    attachment_count = CustomProductAttachment.query.filter_by(product_id=snapshot.id).count()
    if attachment_count <= 0:
        if source_product_id and int(snapshot.id) != int(source_product_id):
            _clone_attachments_between_products(int(source_product_id), int(snapshot.id))
            attachment_count = CustomProductAttachment.query.filter_by(product_id=snapshot.id).count()

        if attachment_count <= 0:
            blob = _coerce_binary_blob(getattr(arch, "primary_image_data", None))
            if blob:
                att = CustomProductAttachment(
                    product_id=snapshot.id,
                    filename=(arch.primary_image_filename or "primary.jpg"),
                    content_type=(arch.primary_image_mime or "image/jpeg"),
                    data=blob,
                    sort_order=1,
                    is_primary=True,
                )
                db.session.add(att)
                db.session.flush()
                snapshot.primary_attachment_id = int(att.id)
                db.session.add(snapshot)

    changed = False
    if int(arch.original_product_id or 0) != int(snapshot.id):
        arch.original_product_id = int(snapshot.id)
        db.session.add(arch)
        changed = True

    if changed:
        db.session.commit()
    else:
        db.session.flush()
    return int(snapshot.id)


# =========================================================
# Pages
# =========================================================
@user_bp.route("/")
def dashboard():
    redirect_resp = require_login()
    if redirect_resp:
        return redirect_resp

    categories = get_main_categories()
    return render_template("user/dashboard.html", categories=categories)


@user_bp.route("/category/<group_slug>")
def category(group_slug):
    """
    Redirect to archive group view
    """
    redirect_resp = require_login()
    if redirect_resp:
        return redirect_resp

    group, subcategories = get_group_with_subcategories(group_slug)
    if not group:
        flash("دسته‌بندی مورد نظر پیدا نشد.", "danger")
        return redirect(url_for("user.dashboard"))

    # Redirect to archive group instead of showing category placeholder
    return redirect(url_for("archive.archive_group", group_slug=group_slug))


@user_bp.route("/category/<group_slug>/<subcategory_slug>")
def subcategory(group_slug, subcategory_slug):
    redirect_resp = require_login()
    if redirect_resp:
        return redirect_resp

    group, _ = get_group_with_subcategories(group_slug)
    if not group:
        flash("گروه محصول یافت نشد.", "danger")
        return redirect(url_for("user.dashboard"))

    current_sub = None
    subcategories = get_subcategories_for_group(group)
    for sub in subcategories:
        if sub.get("slug") == subcategory_slug:
            current_sub = sub
            break

    if not current_sub:
        flash("زیرشاخه مورد نظر یافت نشد.", "warning")
        return redirect(url_for("user.category", group_slug=group_slug))

    # Get archived items for this subcategory
    from core.archive_service import get_archive_by_group_and_subcat
    archived_items = get_archive_by_group_and_subcat(group_slug, subcategory_slug, limit=100)
    
    # Prepare transient base64 images for template without mutating ORM blob field
    for item in archived_items:
        _attach_primary_image_base64(item)

    return render_template(
        "user/subcategory.html",
        group=group,
        subcategory=current_sub,
        archived_items=archived_items
    )


@user_bp.route("/custom/<group_slug>", methods=["GET", "POST"])
def custom_product(group_slug):
    """
    صفحه ساخت محصول سفارشی.
    - BOM در DB ذخیره می‌شود (CustomProduct + CustomProductLine) با replace_product_lines
    - تصاویر محصول (تا 10 عدد) با list/delete/add پیاده شده است (replace-all behavior)
    - اطلاعات محصول (نام/توضیح/گالوانیزه/سربار) با update_product_info ذخیره می‌شود.
    """
    redirect_resp = require_login()
    if redirect_resp:
        return redirect_resp

    group, subcategories = get_group_with_subcategories(group_slug)
    if not group:
        flash("دسته‌بندی مورد نظر برای ساخت محصول سفارشی پیدا نشد.", "danger")
        return redirect(url_for("user.dashboard"))

    raw_product_id = (request.args.get("product_id") or "").strip()
    archive_id_arg = (request.args.get("archive_id") or "").strip()
    form_product_id = ""
    if request.method == "POST":
        form_product_id = (request.form.get("product_code") or request.form.get("product_id") or "").strip()

    auto_fresh_product = bool(
        request.method == "GET" and
        (not raw_product_id) and
        (not archive_id_arg)
    )

    if raw_product_id:
        product_id = raw_product_id
    elif request.method == "POST" and form_product_id:
        product_id = form_product_id
    elif archive_id_arg:
        product_id = f"{group_slug.upper()}-CUSTOM"
    elif request.method == "GET":
        import uuid
        product_id = f"{group_slug.upper()}-CUSTOM-{uuid.uuid4().hex[:10].upper()}"
    else:
        product_id = f"{group_slug.upper()}-CUSTOM"

    if archive_id_arg:
        try:
            aid = int(archive_id_arg)
            from core.db import db
            from core.models import CustomProductArchive
            arch_for_context = db.session.get(CustomProductArchive, aid)
            if arch_for_context and (not (request.args.get("product_id") or "").strip()):
                product_id = (_safe_str(arch_for_context.product_code) or product_id).strip() or product_id
            _ensure_archive_snapshot_product_id(
                aid,
                preferred_product_code=product_id,
            )
        except Exception:
            pass

    # For "new custom product" entry (without product_id/archive_id), create a fresh isolated
    # product code so old images/BOM from previous work are never shown.
    if request.method == "GET" and auto_fresh_product:
        try:
            uid = _current_user_id_safe()
            if uid:
                update_product_info(uid, product_id, group_slug=group_slug)
        except Exception:
            pass

    admin_datasets = []
    for key, meta in FILES.items():
        admin_datasets.append({
            "key": key,
            "label": meta.get("label") or key,
            "filename": meta.get("filename", ""),
            "section": meta.get("section", ""),
            "pricing_mode": meta.get("pricing_mode", "per_row"),
            "price_cols": meta.get("price_cols", []),
            "category_col": meta.get("category_col"),
        })
    admin_datasets = sorted(admin_datasets, key=lambda x: x["label"])

    if request.method == "POST":
        # log raw POST arrival for debugging
        try:
            import os
            from core.common import now_utc_plus_0330
            log_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
            os.makedirs(log_dir, exist_ok=True)
            fpath = os.path.join(log_dir, "archive_post_reached.log")
            with open(fpath, "a", encoding="utf-8") as f:
                f.write(f"{now_utc_plus_0330().isoformat()} POST to /user/custom/{group_slug} by session_user={session.get('user')}\n")
        except Exception:
            pass

        uid = _current_user_id_safe()
        if not uid:
            flash("لطفاً ابتدا وارد سامانه شوید.", "warning")
            return redirect(url_for("login"))

        product_name = (request.form.get("product_name") or "").strip()
        product_desc = (request.form.get("product_desc") or "").strip()

        include_galvanize = _bool_from_form(request.form.get("include_galvanize"))
        overhead_percent_raw = request.form.get("overhead_percent")
        overhead_percent = None
        if overhead_percent_raw is not None and _safe_str(overhead_percent_raw) != "":
            overhead_percent = _safe_float(overhead_percent_raw, 0.0)
            if overhead_percent < 0:
                overhead_percent = 0.0

        bom_json = (request.form.get("bom_json") or "").strip()
        bom_lines: List[Dict[str, Any]] = []
        if bom_json:
            try:
                bom_lines = json.loads(bom_json)
                if not isinstance(bom_lines, list):
                    bom_lines = []
                    # Debug log
                    print(f"DEBUG: BOM نامعتبر بود - نوع: {type(bom_lines)}")
                    print(f"DEBUG: مقدار (اول 300): {repr(bom_json)[:300]}")
                    flash("⚠️ BOM نامعتبر بود.", "warning")
                else:
                    print(f"DEBUG: BOM موفق - {len(bom_lines)} items")
            except json.JSONDecodeError as e:
                bom_lines = []
                # Debug log
                print(f"DEBUG: خطا در JSON.loads BOM: {str(e)}")
                print(f"DEBUG: JSON دریافتی (اول 300): {repr(bom_json)[:300]}")
                flash("⚠️ BOM نامعتبر بود.", "warning")
            except Exception as e:
                bom_lines = []
                # Debug log
                print(f"DEBUG: خطای غیر منتظره: {str(e)}")
                print(f"DEBUG: JSON دریافتی (اول 300): {repr(bom_json)[:300]}")
                flash("⚠️ BOM نامعتبر بود.", "warning")

        selected_keys_csv = (request.form.get("selected_datasets") or "").strip()
        selected_keys = [k for k in selected_keys_csv.split(",") if k.strip()]

        # Handle main image selection (index-based)
        main_image_index = -1
        try:
            mi = request.form.get("main_image_index", "-1").strip()
            main_image_index = int(mi) if mi != "-1" else -1
        except (ValueError, TypeError):
            main_image_index = -1

        archive_action = (request.form.get("archive_action") or "").strip().lower()
        supervisor_mode = (request.form.get("supervisor_mode") or "").strip() == "1"
        return_to = (request.form.get("return_to") or "").strip()
        is_supervisor_role = (session.get("role") == "supervisor")
        archived_id_raw = request.form.get("archived_id") or None
        main_existing_attachment_id = (request.form.get("main_existing_attachment_id") or "").strip()

        # Never trust client flags for privilege escalation.
        supervisor_mode = bool(supervisor_mode and is_supervisor_role)
        if (not is_supervisor_role) and return_to == "supervisor.dashboard":
            return_to = ""
        if is_supervisor_role and (not supervisor_mode) and return_to == "supervisor.dashboard":
            supervisor_mode = True

        if supervisor_mode and archive_action != "replace":
            archive_action = "replace"

        # track db product id (for linking archive to product attachments)
        product_db_id = None
        product_owner_uid = uid

        try:
            update_product_info(
                uid,
                product_id,
                name=product_name,
                description=product_desc,
                include_galvanize=include_galvanize,
                overhead_percent=overhead_percent,
                group_slug=group_slug,
                allow_non_owner=is_supervisor_role,
            )

            if product_db_id is None:
                try:
                    from core.models import CustomProduct
                    p = CustomProduct.query.filter_by(product_code=product_id).first()
                    if p:
                        product_db_id = int(p.id)
                        if is_supervisor_role and p.created_by_user_id:
                            product_owner_uid = int(p.created_by_user_id)
                except Exception:
                    product_db_id = None
                    product_owner_uid = uid

            replace_product_lines(
                uid,
                product_id,
                bom_lines,
                group_slug=group_slug,
                allow_non_owner=is_supervisor_role,
            )

            new_imgs = _read_images_from_request("product_images")
            primary_image_data = None
            primary_image_filename = ""
            primary_image_mime = "image/jpeg"
            
            if new_imgs:
                result = _add_attachments_keep_existing(product_owner_uid, product_id, new_imgs, group_slug=group_slug)
                created_ids = result.get("created_ids") if isinstance(result, dict) else []

                # Prefer existing attachment as main if user selected
                if main_existing_attachment_id:
                    try:
                        att_id = int(main_existing_attachment_id)
                        set_primary_attachment(product_owner_uid, product_id, att_id, group_slug=group_slug)
                        from core.models import CustomProductAttachment
                        att = CustomProductAttachment.query.filter_by(id=att_id).first()
                        if att:
                            primary_image_filename = att.filename
                            primary_image_mime = att.content_type
                            primary_image_data = att.data
                    except Exception:
                        pass
                elif created_ids and main_image_index >= 0 and main_image_index < len(created_ids):
                    try:
                        att_id = int(created_ids[main_image_index])
                        set_primary_attachment(product_owner_uid, product_id, att_id, group_slug=group_slug)
                        primary_image_filename, primary_image_mime, primary_image_data = new_imgs[main_image_index]
                    except Exception:
                        pass
                elif created_ids:
                    try:
                        att_id = int(created_ids[0])
                        set_primary_attachment(product_owner_uid, product_id, att_id, group_slug=group_slug)
                    except Exception:
                        pass
                    try:
                        primary_image_filename, primary_image_mime, primary_image_data = new_imgs[0]
                    except Exception:
                        pass
            elif main_existing_attachment_id:
                try:
                    att_id = int(main_existing_attachment_id)
                    set_primary_attachment(product_owner_uid, product_id, att_id, group_slug=group_slug)
                    from core.models import CustomProductAttachment
                    att = CustomProductAttachment.query.filter_by(id=att_id).first()
                    if att:
                        primary_image_filename = att.filename
                        primary_image_mime = att.content_type
                        primary_image_data = att.data
                except Exception:
                    pass

            primary_image_data = _coerce_binary_blob(primary_image_data)

            # Calculate final price
            final_price = 0.0
            try:
                final_price = _safe_float(request.form.get("grand_total", 0), 0.0)
            except Exception:
                pass

            # ذخیره در ارشیو یا جایگزینی

            # DEBUG LOGS
            try:
                import logging
                logging.getLogger('archive_flow').info(f"archive_action={archive_action} archived_id={archived_id_raw} product_name={(request.form.get('product_name') or '')} grand_total={(request.form.get('grand_total') or '')}")
            except Exception:
                pass

            # Write incoming request to file for deterministic test debugging (robust)
            try:
                import os
                from core.common import now_utc_plus_0330
                log_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
                os.makedirs(log_dir, exist_ok=True)
                in_file = os.path.join(log_dir, "archive_replace_incoming.log")
                with open(in_file, "a", encoding="utf-8") as f:
                    f.write(
                        f"{now_utc_plus_0330().isoformat()} incoming archive_action={archive_action} "
                        f"archived_id={archived_id_raw} product_name={(request.form.get('product_name') or '')} "
                        f"grand_total={(request.form.get('grand_total') or '')} "
                        f"bom_json={(request.form.get('bom_json') or '')[:200]}\n"
                    )
            except Exception as e:
                try:
                    import os
                    from core.common import now_utc_plus_0330
                    log_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
                    os.makedirs(log_dir, exist_ok=True)
                    in_file = os.path.join(log_dir, "archive_replace_incoming_fallback.log")
                    with open(in_file, "a", encoding="utf-8") as f:
                        f.write(f"{now_utc_plus_0330().isoformat()} fallback_err={e} form_keys={list(request.form.keys())}\n")
                except Exception:
                    pass

            try:
                subcategory_slug = (request.form.get("subcategory_slug") or "").strip() or None

                # If user chose to replace an existing archive item
                if archive_action == "replace" and archived_id_raw:
                    try:
                        from core.db import db
                        from core.models import CustomProductArchive

                        aid = int(archived_id_raw)
                        existing = CustomProductArchive.query.get(aid)
                        if not existing:
                            flash("⚠️ آیتم آرشیو برای جایگزینی یافت نشد.", "warning")
                        else:
                            # Update fields
                            existing.product_name = product_name
                            existing.product_desc = product_desc
                            existing.group_slug = group_slug
                            existing.subcategory_slug = subcategory_slug
                            existing.bom_json = bom_lines
                            existing.final_price = float(final_price or 0.0)
                            existing.total_weight_kg = _safe_float(request.form.get("total_weight", 0), 0.0)
                            if supervisor_mode:
                                existing.status = "reviewed"
                                existing.supervisor_id = uid
                            else:
                                existing.status = "draft"

                            # Only replace primary image if new image was uploaded
                            if primary_image_data:
                                existing.primary_image_data = primary_image_data
                                existing.primary_image_filename = primary_image_filename
                                existing.primary_image_mime = primary_image_mime
                            else:
                                normalized_existing_blob = _coerce_binary_blob(existing.primary_image_data)
                                if normalized_existing_blob and normalized_existing_blob != existing.primary_image_data:
                                    existing.primary_image_data = normalized_existing_blob

                            # Keep a per-archive snapshot product to avoid cross-archive image interference.
                            snapshot_pid = _sync_archive_snapshot_product(
                                archive_product_code=(existing.product_code or product_id),
                                source_product_id=product_db_id,
                                owner_uid=int(product_owner_uid or uid),
                                group_slug=group_slug,
                                subcategory_slug=subcategory_slug,
                                product_name=product_name,
                                product_desc=product_desc,
                                include_galvanize=include_galvanize,
                                overhead_percent=overhead_percent,
                                bom_lines=bom_lines,
                                fallback_primary_image=(
                                    primary_image_filename,
                                    primary_image_mime,
                                    primary_image_data,
                                ) if primary_image_data else None,
                            )
                            if snapshot_pid:
                                existing.original_product_id = int(snapshot_pid)
                            elif product_db_id:
                                existing.original_product_id = product_db_id

                            # persist changes
                            try:
                                from core.common import now_utc_plus_0330
                                existing.updated_at = now_utc_plus_0330()
                            except Exception:
                                pass

                            db.session.add(existing)
                            db.session.commit()

                            # Write a small success log with before/after snapshot for debugging tests
                            try:
                                import logging, json as _json, os
                                from core.common import now_utc_plus_0330
                                log_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
                                os.makedirs(log_dir, exist_ok=True)
                                success_file = os.path.join(log_dir, "archive_replace_success.log")
                                with open(success_file, "a", encoding="utf-8") as f:
                                    f.write(
                                        f"{now_utc_plus_0330().isoformat()} replaced_id={existing.id} by_user={uid} "
                                        f"name={product_name} final_price={final_price} "
                                        f"bom_lines={_json.dumps(bom_lines, ensure_ascii=False)}\n"
                                    )
                            except Exception:
                                pass

                            try:
                                import logging
                                logging.getLogger('archive').info(f"archive replaced id={existing.id} by user={uid}")
                            except Exception:
                                pass
                            flash("✅ محصول ارشیو جایگزین شد.", "success")
                    except Exception as ee:
                        try:
                            from core.db import db
                            db.session.rollback()
                        except Exception:
                            pass
                        # Write detailed traceback for debugging
                        try:
                            import traceback, os
                            from core.common import now_utc_plus_0330
                            tb = traceback.format_exc()
                            log_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'logs')
                            os.makedirs(log_dir, exist_ok=True)
                            log_file = os.path.join(log_dir, 'archive_replace_errors.log')
                            with open(log_file, 'a', encoding='utf-8') as f:
                                f.write(f"{now_utc_plus_0330().isoformat()} archived_id={archived_id_raw} err={ee}\n{tb}\n")
                        except Exception:
                            pass
                        flash(f"⚠️ جایگزینی آرشیو ناموفق: {ee}", "warning")
                else:
                    # Default: save as new archived product (existing behavior)
                    from core.archive_service import archive_product
                    import uuid
                    from core.common import now_utc_plus_0330

                    # Generate unique product code with timestamp/uuid for archive
                    timestamp_suffix = now_utc_plus_0330().strftime("%Y%m%d%H%M%S")
                    unique_code = f"{product_id}-{timestamp_suffix[:8]}-{str(uuid.uuid4())[:8].upper()}"

                    snapshot_pid = _sync_archive_snapshot_product(
                        archive_product_code=unique_code,
                        source_product_id=product_db_id,
                        owner_uid=int(product_owner_uid or uid),
                        group_slug=group_slug,
                        subcategory_slug=subcategory_slug,
                        product_name=product_name,
                        product_desc=product_desc,
                        include_galvanize=include_galvanize,
                        overhead_percent=overhead_percent,
                        bom_lines=bom_lines,
                        fallback_primary_image=(
                            primary_image_filename,
                            primary_image_mime,
                            primary_image_data,
                        ) if primary_image_data else None,
                    )

                    archive_product(
                        product_id=(snapshot_pid or product_db_id),
                        product_code=unique_code,
                        product_name=product_name,
                        product_desc=product_desc,
                        group_slug=group_slug,
                        subcategory_slug=subcategory_slug,
                        primary_image_data=primary_image_data,
                        primary_image_filename=primary_image_filename,
                        primary_image_mime=primary_image_mime,
                        bom_json=bom_lines,
                        final_price=final_price,
                        total_weight_kg=_safe_float(request.form.get("total_weight", 0), None),
                    )
                    flash("✅ محصول در ارشیو ذخیره شد.", "success")
            except Exception as e:
                flash(f"⚠️ ذخیره/بروزرسانی آرشیو ناموفق: {e}", "warning")

            flash("✅ محصول و BOM ذخیره شد.", "success")
        except Exception as e:
            # Log full traceback for debugging
            try:
                import traceback, os
                from core.common import now_utc_plus_0330
                tb = traceback.format_exc()
                log_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'logs')
                os.makedirs(log_dir, exist_ok=True)
                log_file = os.path.join(log_dir, 'archive_replace_errors.log')
                with open(log_file, 'a', encoding='utf-8') as f:
                    f.write(f"{now_utc_plus_0330().isoformat()} outer_save_error archived_id={(request.form.get('archived_id') or '')} err={e}\n{tb}\n")
            except Exception:
                pass
            flash(f"⚠️ ذخیره ناموفق بود: {e}", "danger")

        if selected_keys:
            flash(f"✅ دیتاست‌های انتخاب شده: {', '.join(selected_keys)}", "success")

        # Redirect to requested return target (supervisor) or clean user page
        if is_supervisor_role and return_to == "supervisor.dashboard":
            return redirect(url_for("supervisor.dashboard"))
        return redirect(url_for("user.custom_product", group_slug=group_slug))

    # If archive_id provided, load archived product for customization
    settings_owner_uid = None
    archive_payload = None
    try:
        archive_id = request.args.get("archive_id")
        if archive_id:
            from core.archive_service import get_archive_item
            import base64
            try:
                aid = int(archive_id)
                arch = get_archive_item(aid)
                if arch:
                    primary_blob = _coerce_binary_blob(getattr(arch, "primary_image_data", None))
                    archive_payload = {
                        "id": arch.id,
                        "product_name": arch.product_name,
                        "product_desc": arch.product_desc,
                        "product_code": arch.product_code,
                        "bom_json": arch.bom_json or [],
                        "primary_image_base64": base64.b64encode(primary_blob).decode("utf-8") if primary_blob else None,
                        "primary_image_mime": arch.primary_image_mime,
                        "primary_image_filename": arch.primary_image_filename,
                        "group_slug": arch.group_slug,
                        "subcategory_slug": arch.subcategory_slug,
                        "created_by_user_id": int(arch.created_by_user_id) if getattr(arch, "created_by_user_id", None) else None,
                    }
                    if archive_payload.get("created_by_user_id"):
                        settings_owner_uid = int(archive_payload.get("created_by_user_id"))
            except Exception:
                archive_payload = None
    except Exception:
        archive_payload = None

    is_supervisor_role = (session.get("role") == "supervisor")
    supervisor_mode = bool(is_supervisor_role and (request.args.get("supervisor") or "").strip() == "1")
    return_to = (request.args.get("return_to") or "").strip()
    if (not is_supervisor_role) and return_to == "supervisor.dashboard":
        return_to = ""
    if not supervisor_mode:
        settings_owner_uid = None
    elif settings_owner_uid is None:
        try:
            from core.models import CustomProduct
            p = CustomProduct.query.filter_by(product_code=product_id).first()
            if p and p.created_by_user_id:
                settings_owner_uid = int(p.created_by_user_id)
        except Exception:
            settings_owner_uid = None

    return render_template(
        "user/custom_product.html",
        group=group,
        subcategories=subcategories,
        admin_datasets=admin_datasets,
        product_id=product_id,
        archived_product=archive_payload,
        supervisor_mode=supervisor_mode,
        return_to=return_to,
        settings_owner_uid=settings_owner_uid,
    )


# =========================================================
# Datasets API (dropdown/search list)
# =========================================================
@user_bp.get("/api/datasets/<key>")
def user_dataset_items(key):
    auth_resp = require_login_json()
    if auth_resp:
        return auth_resp

    q = (request.args.get("q") or "").strip().lower()
    try:
        limit = int(request.args.get("limit") or 0)
    except Exception:
        limit = 0

    def _filter_items(items):
        if not q:
            return items
        out = []
        for it in (items or []):
            blob = (str(it.get("item_key", "")) + " " + str(it.get("item_name", "")) + " " + str(it.get("dataset_label", ""))).lower()
            if q in blob:
                out.append(it)
        return out

    def _apply_limit(items):
        if limit and limit > 0:
            return (items or [])[:limit]
        return items or []

    if key == "__all__":
        all_items = []
        metas = []
        for ds_key, meta in FILES.items():
            payload = get_dataset_items_for_api(ds_key)
            if not isinstance(payload, dict) or not payload.get("ok"):
                continue
            metas.append(payload.get("meta") or {})
            for it in (payload.get("items") or []):
                it2 = dict(it)
                it2["dataset_key"] = it2.get("dataset_key") or ds_key
                it2["dataset_label"] = it2.get("dataset_label") or meta.get("label") or ds_key
                all_items.append(it2)

        all_items = _apply_limit(_filter_items(all_items))

        return jsonify({
            "ok": True,
            "key": "__all__",
            "meta": {
                "label": "همه دیتاست‌ها",
                "filename": "",
                "section": "all",
                "pricing_mode": "mixed",
            },
            "items": all_items,
            "datasets_meta": metas,
        })

    payload = get_dataset_items_for_api(key)
    if not isinstance(payload, dict) or not payload.get("ok"):
        return jsonify(payload if isinstance(payload, dict) else {"ok": False, "error": "load_failed"}), 404

    items = payload.get("items") or []
    items = _apply_limit(_filter_items(items))
    payload["items"] = items
    payload["key"] = key

    return jsonify(payload)


# =========================================================
# Item detail API (Popup/Properties)
# =========================================================
@user_bp.get("/api/item_detail")
def api_item_detail_query():
    auth_resp = require_login_json()
    if auth_resp:
        return auth_resp

    dataset_key = (request.args.get("dataset_key") or "").strip()
    item_key = (request.args.get("item_key") or "").strip()

    if not dataset_key or not item_key:
        return jsonify({"ok": False, "error": "missing_params"}), 400

    payload, status = get_user_item_detail(dataset_key, item_key)
    return jsonify(payload), status


# =========================================================
# ✅ Settings API (persistent per user)
# =========================================================
@user_bp.get("/api/settings")
def api_settings_get():
    auth_resp = require_login_json()
    if auth_resp:
        return auth_resp

    payload, status = get_custom_pricing_settings(owner_user_id=_requested_owner_uid_arg())
    return jsonify(payload), status


@user_bp.post("/api/settings")
def api_settings_set():
    auth_resp = require_login_json()
    if auth_resp:
        return auth_resp

    data = request.get_json(silent=True) or {}
    payload, status = set_custom_pricing_settings(data, owner_user_id=_requested_owner_uid_arg())
    return jsonify(payload), status


# =========================================================
# ✅ Compatibility: /api/laser/settings  (اگر فرانت قدیمی صدا می‌زند)
# =========================================================
@user_bp.get("/api/laser/settings")
def api_laser_settings_get():
    auth_resp = require_login_json()
    if auth_resp:
        return auth_resp
    payload, status = get_custom_pricing_settings(owner_user_id=_requested_owner_uid_arg())
    return jsonify(payload), status


@user_bp.post("/api/laser/settings")
def api_laser_settings_set():
    auth_resp = require_login_json()
    if auth_resp:
        return auth_resp

    data = request.get_json(silent=True) or {}
    st = data.get("settings") if isinstance(data.get("settings"), dict) else data
    if not isinstance(st, dict):
        return jsonify({"ok": False, "error": "invalid_payload"}), 400

    payload, status = set_custom_pricing_settings(st, owner_user_id=_requested_owner_uid_arg())
    return jsonify(payload), status


# =========================================================
# ✅ Sheet search (excel fallback)
# =========================================================
@user_bp.get("/api/sheet/search")
def api_sheet_search():
    auth_resp = require_login_json()
    if auth_resp:
        return auth_resp

    q = (request.args.get("q") or "").strip()
    try:
        limit_i = int(request.args.get("limit") or 60)
    except Exception:
        limit_i = 60

    payload, status = search_sheet_options(query=q, limit=limit_i)
    return jsonify(payload), status


# ======================================================
# ✅ Custom product computed payload (DB pricing engine)
# =========================================================
@user_bp.get("/api/custom_product/lines")
def api_custom_product_lines():
    auth_resp = require_login_json()
    if auth_resp:
        return auth_resp

    product_id = (request.args.get("product_id") or "default").strip() or "default"
    payload, status = get_custom_product_lines(product_id)
    return jsonify(payload), status


# =========================================================
# ✅ Custom product attachments (preview uploaded images)
# =========================================================
@user_bp.get("/api/custom_product/attachments")
def api_custom_product_attachments():
    auth_resp = require_login_json()
    if auth_resp:
        return auth_resp

    product_id = (request.args.get("product_id") or "").strip()
    archive_id = (request.args.get("archive_id") or "").strip()
    if not product_id and not archive_id:
        return jsonify({"ok": True, "attachments": []})

    uid = _current_user_id_safe()
    if not uid:
        return jsonify({"ok": False, "error": "auth_required"}), 401

    is_supervisor = session.get("role") == "supervisor"
    try:
        from core.db import db
        from core.models import CustomProduct, CustomProductAttachment
        import base64

        p = None
        if archive_id:
            try:
                aid = int(archive_id)
                snapshot_pid = _ensure_archive_snapshot_product_id(
                    aid,
                    preferred_product_code=product_id or None,
                )
                if snapshot_pid:
                    p = db.session.get(CustomProduct, int(snapshot_pid))
            except Exception:
                p = None
        if p is None and product_id:
            p = CustomProduct.query.filter_by(product_code=product_id).first()
        if not p:
            return jsonify({"ok": True, "attachments": []})

        if not is_supervisor and int(p.created_by_user_id or 0) != int(uid):
            return jsonify({"ok": False, "error": "forbidden"}), 403

        rows = (
            CustomProductAttachment.query
            .filter_by(product_id=p.id)
            .order_by(CustomProductAttachment.sort_order.asc(), CustomProductAttachment.id.asc())
            .all()
        )
        # fallback only for non-archive flow; archive flow must stay isolated
        if (not rows) and (not archive_id) and product_id:
            p2 = CustomProduct.query.filter_by(product_code=product_id).first()
            if p2 and p2.id != p.id:
                rows = (
                    CustomProductAttachment.query
                    .filter_by(product_id=p2.id)
                    .order_by(CustomProductAttachment.sort_order.asc(), CustomProductAttachment.id.asc())
                    .all()
                )

        out = []
        for r in rows:
            data_b64 = ""
            try:
                data_b64 = base64.b64encode(r.data).decode("ascii")
            except Exception:
                data_b64 = ""
            out.append({
                "id": r.id,
                "filename": r.filename,
                "content_type": r.content_type,
                "is_primary": bool(getattr(r, "is_primary", False)),
                "data_b64": data_b64,
            })

        return jsonify({"ok": True, "attachments": out})
    except Exception as e:
        return jsonify({"ok": False, "error": "load_failed", "detail": str(e)}), 500


@user_bp.post("/api/custom_product/attachments/upload")
def api_custom_product_attachments_upload():
    auth_resp = require_login_json()
    if auth_resp:
        return auth_resp

    uid = _current_user_id_safe()
    if not uid:
        return jsonify({"ok": False, "error": "auth_required"}), 401

    product_id = (request.form.get("product_id") or "").strip()
    archive_id = (request.form.get("archive_id") or "").strip()

    if not product_id and not archive_id:
        return jsonify({"ok": False, "error": "missing_id"}), 400

    try:
        from core.db import db
        from core.models import CustomProduct
        from core.custom_product_db_service import add_attachments

        p = None
        if archive_id:
            try:
                aid = int(archive_id)
                snapshot_pid = _ensure_archive_snapshot_product_id(
                    aid,
                    preferred_product_code=product_id or None,
                )
                if snapshot_pid:
                    p = db.session.get(CustomProduct, int(snapshot_pid))
            except Exception:
                p = None
        if p is None and product_id:
            p = CustomProduct.query.filter_by(product_code=product_id).first()
        if not p:
            return jsonify({"ok": False, "error": "product_not_found"}), 404

        is_supervisor = session.get("role") == "supervisor"
        if not is_supervisor and int(p.created_by_user_id or 0) != int(uid):
            return jsonify({"ok": False, "error": "forbidden"}), 403

        owner_uid = int(p.created_by_user_id) if (is_supervisor and p.created_by_user_id) else uid
        new_imgs = _read_images_from_request("product_images")
        if not new_imgs:
            return jsonify({"ok": False, "error": "no_files"}), 400

        out = add_attachments(owner_uid, p.product_code, new_imgs, group_slug=p.group_slug)
        return jsonify({"ok": True, "result": out})
    except Exception as e:
        return jsonify({"ok": False, "error": "upload_failed", "detail": str(e)}), 500


@user_bp.post("/api/custom_product/attachments/<int:attachment_id>/delete")
def api_custom_product_attachment_delete(attachment_id: int):
    auth_resp = require_login_json()
    if auth_resp:
        return auth_resp

    uid = _current_user_id_safe()
    if not uid:
        return jsonify({"ok": False, "error": "auth_required"}), 401

    try:
        from core.models import CustomProductAttachment, CustomProduct

        att = CustomProductAttachment.query.get(int(attachment_id))
        if not att:
            return jsonify({"ok": False, "error": "not_found"}), 404

        p = CustomProduct.query.get(int(att.product_id))
        if not p:
            return jsonify({"ok": False, "error": "product_not_found"}), 404

        is_supervisor = session.get("role") == "supervisor"
        if not is_supervisor and int(p.created_by_user_id or 0) != int(uid):
            return jsonify({"ok": False, "error": "forbidden"}), 403

        owner_uid = int(p.created_by_user_id) if (is_supervisor and p.created_by_user_id) else uid
        out = delete_attachment(owner_uid, p.product_code, int(attachment_id), group_slug=p.group_slug)
        return jsonify(out if isinstance(out, dict) else {"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": "delete_failed", "detail": str(e)}), 500


# =========================================================
# ✅ Optional: Save via JSON (for final UI AJAX)
# =========================================================
@user_bp.post("/api/custom_product/save")
def api_custom_product_save():
    auth_resp = require_login_json()
    if auth_resp:
        return auth_resp

    uid = _current_user_id_safe()
    if not uid:
        return jsonify({"ok": False, "error": "auth_required"}), 401

    data = request.get_json(silent=True) or {}
    product_id = _safe_str(data.get("product_id") or "default") or "default"
    group_slug = _safe_str(data.get("group_slug") or "") or None

    product = data.get("product") if isinstance(data.get("product"), dict) else {}
    lines = data.get("lines") if isinstance(data.get("lines"), list) else []

    name = _safe_str(product.get("name") or "")
    description = _safe_str(product.get("description") or "")
    include_galvanize = bool(product.get("include_galvanize")) if product.get("include_galvanize") is not None else None

    overhead_percent = None
    if product.get("overhead_percent") is not None and _safe_str(product.get("overhead_percent")) != "":
        overhead_percent = _safe_float(product.get("overhead_percent"), 0.0)
        if overhead_percent < 0:
            overhead_percent = 0.0

    try:
        update_product_info(
            uid,
            product_id,
            name=name if name != "" else None,
            description=description if description != "" else None,
            include_galvanize=include_galvanize,
            overhead_percent=overhead_percent,
            group_slug=group_slug,
        )
        out = replace_product_lines(uid, product_id, lines, group_slug=group_slug)
        return jsonify(out), 200 if isinstance(out, dict) and out.get("ok") else 400
    except Exception as e:
        return jsonify({"ok": False, "error": "save_failed", "detail": str(e)}), 500
