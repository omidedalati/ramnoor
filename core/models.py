# core/models.py
# -*- coding: utf-8 -*-
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from core.common import now_utc_plus_0330
from core.db import db


# =========================================================
# Roles
# =========================================================

VALID_ROLES: List[str] = [
    "user",
    "admin",
    "project_control",
    "app_admin",
    "supervisor",
]


def _clean_role(r: Optional[str]) -> str:
    return (r or "").strip()


def _unique_keep_order(items: List[str]) -> List[str]:
    out: List[str] = []
    for x in items:
        x = _clean_role(x)
        if x and x not in out:
            out.append(x)
    return out


# =========================================================
# Users
# =========================================================

class User(db.Model, UserMixin):
    __tablename__ = "user"

    id = db.Column(db.Integer, primary_key=True)

    username = db.Column(db.String(80), unique=True, nullable=False, index=True)

    # رول فعال
    role = db.Column(db.String(32), nullable=False, default="user")

    # رول‌های مجاز کاربر (comma-separated). اگر خالی باشد => فقط role فعال
    roles = db.Column(db.String(255), nullable=True, default="")

    password_hash = db.Column(db.String(255), nullable=False)

    is_active = db.Column(db.Boolean, nullable=False, default=True)

    created_at = db.Column(db.DateTime, nullable=False, default=now_utc_plus_0330)

    # -----------------------
    # Password helpers
    # -----------------------
    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash or "", raw_password or "")

    # -----------------------
    # Multi-role helpers
    # -----------------------
    def get_roles(self) -> List[str]:
        active = _clean_role(self.role) or "user"
        raw = (self.roles or "").strip()

        if not raw:
            return [active]

        parts = [p.strip() for p in raw.split(",")]
        parts = _unique_keep_order([p for p in parts if p])

        parts = [r for r in parts if r in VALID_ROLES]

        if active not in parts:
            parts.insert(0, active)

        return parts or [active]

    def has_role(self, role: str) -> bool:
        role = _clean_role(role)
        if not role:
            return False
        return role in self.get_roles()

    def set_roles(self, roles_list: List[str]) -> None:
        clean = _unique_keep_order([r for r in (roles_list or []) if _clean_role(r) in VALID_ROLES])
        self.roles = ",".join(clean)

        if clean:
            if _clean_role(self.role) not in clean:
                self.role = clean[0]
        else:
            if _clean_role(self.role) not in VALID_ROLES:
                self.role = "user"
            self.roles = self.role

    def ensure_active_role(self) -> None:
        active = _clean_role(self.role)
        roles = self.get_roles()

        if (not active) or (active not in VALID_ROLES) or (active not in roles):
            self.role = roles[0] if roles else "user"
            self.set_roles(roles if roles else [self.role])

    @property
    def active_role(self) -> str:
        return _clean_role(self.role) or "user"

    def __repr__(self) -> str:
        return (
            f"<User id={self.id} username={self.username!r} "
            f"role={self.role!r} roles={self.roles!r} active={self.is_active}>"
        )


# =========================================================
# Custom Product (BOM)
# =========================================================

class CustomProduct(db.Model):
    """
    BOM محصول سفارشی.
    product_code همان product_id فرانت است (مثلاً POLE-CUSTOM-...).
    """
    __tablename__ = "custom_product"

    id = db.Column(db.Integer, primary_key=True)

    product_code = db.Column(db.String(64), unique=True, nullable=False, index=True)

    group_slug = db.Column(db.String(32), nullable=True, index=True)
    subcategory_slug = db.Column(db.String(64), nullable=True, index=True)

    name = db.Column(db.String(255), nullable=True, default="")
    description = db.Column(db.Text, nullable=True, default="")

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)

    # ✅ Primary image for product (optional)
    primary_attachment_id = db.Column(
        db.Integer,
        db.ForeignKey("custom_product_attachment.id"),
        nullable=True,
        index=True,
    )

    # گزینه‌های محاسبه
    include_galvanize = db.Column(db.Boolean, nullable=False, default=False)

    # سربار انتخابی برای همین BOM (درصد)
    overhead_percent = db.Column(db.Float, nullable=False, default=0.0)

    created_at = db.Column(db.DateTime, nullable=False, default=now_utc_plus_0330)
    updated_at = db.Column(db.DateTime, nullable=False, default=now_utc_plus_0330, onupdate=now_utc_plus_0330)

    created_by = db.relationship("User", backref=db.backref("custom_products", lazy="dynamic"))

    lines = db.relationship(
        "CustomProductLine",
        back_populates="product",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )

    attachments = db.relationship(
        "CustomProductAttachment",
        back_populates="product",
        cascade="all, delete-orphan",
        lazy="dynamic",
        foreign_keys="CustomProductAttachment.product_id",
    )

    # ✅ convenience relationship (non-owning)
    primary_attachment = db.relationship(
        "CustomProductAttachment",
        foreign_keys=[primary_attachment_id],
        uselist=False,
        viewonly=True,
    )

    def __repr__(self) -> str:
        return f"<CustomProduct id={self.id} code={self.product_code!r} group={self.group_slug!r} sub={self.subcategory_slug!r}>"


class CustomProductLine(db.Model):
    """
    یک سطر BOM.

    line_kind نمونه‌ها:
      - item        (آیتم دیتاست با qty*unit_price)
      - pipe        (طول*وزن/متر*قیمت/کیلو)
      - profile     (طول*وزن/متر*قیمت/کیلو)  ← طبق نیاز توسعه
      - paint       (وزن*قیمت/کیلو)          ← طبق نیاز توسعه
      - manual      (سطر دستی: عنوان/qty/unit_price/desc)
      - fixed       (سطرهای ثابت: جوش/پرداخت/پیچ‌ومهره/...)
      - felt        (qty به kg، قیمت/kg از Settings)
      - plastic     (qty به kg محاسبه‌ای از نمد * 0.8 ، قیمت/kg از Settings)
      - labor       (qty به hour، قیمت/hour از Settings)
      - sheet_work  (ورق‌کاری: ابعاد + ضخامتِ ورودی کاربر + قیمت/kg)
      - galvanize   (آیتم‌های انتخابی گالوانیزه: تجمیع وزن و نرخ/kg برحسب ضخامت)
      - transport   (حمل تا گالوانیزه: ورودی مستقیم)
      - overhead    (صرفاً برای نمایش/ثبت در BOM در صورت نیاز)
    """
    __tablename__ = "custom_product_line"

    id = db.Column(db.Integer, primary_key=True)

    product_id = db.Column(db.Integer, db.ForeignKey("custom_product.id"), nullable=False, index=True)

    # line_id فرانت (برای upsert)
    line_key = db.Column(db.String(80), nullable=False)

    line_kind = db.Column(db.String(32), nullable=False, index=True)

    sort_order = db.Column(db.Integer, nullable=False, default=0, index=True)

    # عنوان/نام قطعه (سطر دستی یا عنوان سفارشی)
    title = db.Column(db.String(255), nullable=True, default="")

    # توضیحات زیر نام قطعه (فونت ریزتر در UI)
    description = db.Column(db.Text, nullable=True, default="")

    # اتصال به دیتاست
    dataset_key = db.Column(db.String(64), nullable=True, index=True)
    item_key = db.Column(db.String(128), nullable=True, index=True)
    item_name = db.Column(db.String(255), nullable=True, default="")

    # عمومی
    qty = db.Column(db.Float, nullable=False, default=1.0)
    unit = db.Column(db.String(32), nullable=True, default="")  # kg, m, hour, pc, ...
    unit_price = db.Column(db.Float, nullable=False, default=0.0)
    weight_kg = db.Column(db.Float, nullable=True)  # اگر معنی داشت/محاسبه شد

    # ابعاد (برای ورق‌کاری و برخی سناریوها)
    length_mm = db.Column(db.Float, nullable=True)
    width_mm = db.Column(db.Float, nullable=True)
    thickness_mm = db.Column(db.Float, nullable=True)  # ✅ ورق: کاربر وارد می‌کند

    # pipe/profile
    weight_per_m = db.Column(db.Float, nullable=True)   # kg/m
    price_per_kg = db.Column(db.Float, nullable=True)   # ریال/kg (مثلاً برای رنگ/مواد وزنی)

    # sheet_work نوع قطعه ورقی
    sheet_kind = db.Column(db.String(32), nullable=True, index=True)  # ring/plate/gusset/...

    # لیزر (برای sheet_work یا هر نوعی که نیاز داشته باشد)
    laser_lifts = db.Column(db.Float, nullable=True)
    laser_meters = db.Column(db.Float, nullable=True)

    # داده‌های متغیر
    payload_json = db.Column(db.JSON, nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=now_utc_plus_0330)
    updated_at = db.Column(db.DateTime, nullable=False, default=now_utc_plus_0330, onupdate=now_utc_plus_0330)

    product = db.relationship("CustomProduct", back_populates="lines")

    __table_args__ = (
        db.UniqueConstraint("product_id", "line_key", name="uq_custom_product_line_product_linekey"),
        db.Index("ix_custom_product_line_product_kind", "product_id", "line_kind"),
        db.Index("ix_custom_product_line_product_order", "product_id", "sort_order"),
    )

    def __repr__(self) -> str:
        return f"<CustomProductLine id={self.id} product_id={self.product_id} kind={self.line_kind!r} key={self.line_key!r}>"


class CustomProductAttachment(db.Model):
    """
    تصاویر مربوط به خود محصول (BOM) — تا ۱۰ عکس (کنترل در سرویس).
    ذخیره در DB (BLOB).
    """
    __tablename__ = "custom_product_attachment"

    id = db.Column(db.Integer, primary_key=True)

    product_id = db.Column(db.Integer, db.ForeignKey("custom_product.id"), nullable=False, index=True)

    filename = db.Column(db.String(255), nullable=False, default="")
    content_type = db.Column(db.String(100), nullable=False, default="application/octet-stream")
    data = db.Column(db.LargeBinary, nullable=False)

    sort_order = db.Column(db.Integer, nullable=False, default=0, index=True)

    # ✅ mark primary vs supplementary
    is_primary = db.Column(db.Boolean, nullable=False, default=False, index=True)

    uploaded_at = db.Column(db.DateTime, nullable=False, default=now_utc_plus_0330)

    product = db.relationship(
        "CustomProduct",
        back_populates="attachments",
        foreign_keys=[product_id],
    )

    __table_args__ = (
        db.Index("ix_custom_product_attachment_product_order", "product_id", "sort_order"),
        db.Index("ix_custom_product_attachment_product_primary", "product_id", "is_primary"),
    )

    def __repr__(self) -> str:
        return f"<CustomProductAttachment id={self.id} product_id={self.product_id} filename={self.filename!r}>"


class CustomProductArchive(db.Model):
    """
    ارشیو محصولات سفارشی — نسخه نهایی ثبت شده.
    ذخیره شده در دسته‌بندی اصلی (گروه/زیرمجموعه).
    """
    __tablename__ = "custom_product_archive"

    id = db.Column(db.Integer, primary_key=True)

    product_code = db.Column(db.String(64), unique=True, nullable=False, index=True)
    product_name = db.Column(db.String(255), nullable=False)
    product_desc = db.Column(db.Text, nullable=True, default="")

    # دسته‌بندی
    group_slug = db.Column(db.String(32), nullable=True, index=True)
    subcategory_slug = db.Column(db.String(64), nullable=True, index=True)

    # عکس اصلی (BLOB)
    primary_image_data = db.Column(db.LargeBinary, nullable=True)
    primary_image_filename = db.Column(db.String(255), nullable=True, default="")
    primary_image_mime = db.Column(db.String(100), nullable=True, default="image/jpeg")

    # محصول اصلی (برای مرجع دو طرفه)
    original_product_id = db.Column(db.Integer, db.ForeignKey("custom_product.id"), nullable=True, index=True)

    # BOM JSON (snapshot)
    bom_json = db.Column(db.JSON, nullable=False)

    # قیمت نهایی (برای نمایش سریع)
    final_price = db.Column(db.Float, nullable=False, default=0.0)

    # for optimistic concurrency control: incremented on each update
    version = db.Column(db.Integer, nullable=False, default=0)
    __mapper_args__ = {"version_id_col": version}

    # وزن کل (برای مرجع)
    total_weight_kg = db.Column(db.Float, nullable=True)

    # ===== Supervisor workflow fields =====
    customer_name = db.Column(db.String(255), nullable=True, index=True)
    supervisor_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    margin_json = db.Column(db.JSON, nullable=True)
    profit_total = db.Column(db.Float, nullable=True, default=0.0)
    weight_obligation = db.Column(db.Float, nullable=True, default=0.0)
    weight_obligation_markup = db.Column(db.Float, nullable=True, default=0.0)
    market_diff = db.Column(db.Float, nullable=True, default=0.0)
    dollar_rate = db.Column(db.Float, nullable=True, default=0.0)
    invoice_total = db.Column(db.Float, nullable=True, default=0.0)
    status = db.Column(db.String(32), nullable=False, default="draft", index=True)
    reuse_count = db.Column(db.Integer, nullable=False, default=0)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now_utc_plus_0330)

    created_by = db.relationship(
        "User",
        foreign_keys=[created_by_user_id],
        backref=db.backref("archived_products", lazy="dynamic"),
    )
    supervisor = db.relationship(
        "User",
        foreign_keys=[supervisor_id],
        backref=db.backref("supervised_archives", lazy="dynamic"),
    )
    original_product = db.relationship("CustomProduct", backref=db.backref("archive_records", lazy="dynamic"))

    def __repr__(self) -> str:
        return f"<CustomProductArchive id={self.id} code={self.product_code!r} price={self.final_price}>"


class CustomProductDraft(db.Model):
    """
    درفت محصول — BOM نیمه‌تمام که کاربر می‌خواهد بعداً ادامه دهد.
    """
    __tablename__ = "custom_product_draft"

    id = db.Column(db.Integer, primary_key=True)

    # معلومات اولیه
    draft_name = db.Column(db.String(255), nullable=False)
    draft_desc = db.Column(db.Text, nullable=True, default="")

    # دسته‌بندی
    group_slug = db.Column(db.String(32), nullable=True, index=True)
    subcategory_slug = db.Column(db.String(64), nullable=True, index=True)

    # BOM JSON (state)
    bom_json = db.Column(db.JSON, nullable=False)

    # تنظیمات
    overhead_percent = db.Column(db.Float, nullable=False, default=0.0)
    include_galvanize = db.Column(db.Boolean, nullable=False, default=False)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now_utc_plus_0330)
    updated_at = db.Column(db.DateTime, nullable=False, default=now_utc_plus_0330, onupdate=now_utc_plus_0330)

    created_by = db.relationship("User", backref=db.backref("drafts", lazy="dynamic"))

    def __repr__(self) -> str:
        return f"<CustomProductDraft id={self.id} name={self.draft_name!r}>"


class CustomerOrder(db.Model):
    """
    لاگ سفارش مشتری برای سوپروایزر
    """
    __tablename__ = "customer_order"

    id = db.Column(db.Integer, primary_key=True)

    archive_id = db.Column(db.Integer, db.ForeignKey("custom_product_archive.id"), nullable=False, index=True)
    customer_name = db.Column(db.String(255), nullable=False, index=True)
    supervisor_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    order_status = db.Column(db.String(32), nullable=False, default="invoiced", index=True)
    snapshot_json = db.Column(db.JSON, nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=now_utc_plus_0330)

    archive = db.relationship("CustomProductArchive", backref=db.backref("customer_orders", lazy="dynamic"))
    supervisor = db.relationship("User", foreign_keys=[supervisor_id], backref=db.backref("customer_orders", lazy="dynamic"))

    __table_args__ = (
        db.Index("ix_customer_order_customer_created", "customer_name", "created_at"),
    )

    def __repr__(self) -> str:
        return f"<CustomerOrder id={self.id} customer={self.customer_name!r} archive_id={self.archive_id}>"


class CustomProductSettings(db.Model):
    """
    تنظیمات هزینه‌ها (پاپ‌آپ تنظیمات) — persistent.
    به ازای هر user یک رکورد.
    """
    __tablename__ = "custom_product_settings"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, unique=True, index=True)

    # ---- Laser ----
    laser_lift_fee = db.Column(db.Float, nullable=False, default=0.0)  # ریال / lift
    # {"2": 400, "3": 550, "4": 700} => ریال / متر
    laser_meter_fee_by_thickness_mm = db.Column(db.JSON, nullable=True)

    # ---- Felt / Plastic ----
    felt_price_per_kg = db.Column(db.Float, nullable=False, default=0.0)
    plastic_price_per_kg = db.Column(db.Float, nullable=False, default=0.0)

    # ---- Labor ----
    labor_price_per_hour = db.Column(db.Float, nullable=False, default=0.0)

    # ---- Galvanize ----
    # {"2": 120000, "3": 140000, "4": 160000} => ریال / kg
    galvanize_price_per_kg_by_thickness_mm = db.Column(db.JSON, nullable=True)
    transport_to_galvanize_default = db.Column(db.Float, nullable=False, default=0.0)

    # ---- Sheet Ops (per hit) ----
    # Press: ریال / ضرب
    sheet_press_fee_per_hit = db.Column(db.Float, nullable=False, default=0.0)
    # Bend: ریال / ضرب (big/small) × (brake/manual)
    sheet_bend_big_brake_fee_per_hit = db.Column(db.Float, nullable=False, default=0.0)
    sheet_bend_big_manual_fee_per_hit = db.Column(db.Float, nullable=False, default=0.0)
    sheet_bend_small_brake_fee_per_hit = db.Column(db.Float, nullable=False, default=0.0)
    sheet_bend_small_manual_fee_per_hit = db.Column(db.Float, nullable=False, default=0.0)

    # ---- Overhead ----
    overhead_default_percent = db.Column(db.Float, nullable=False, default=0.0)

    # ---- Constants ----
    steel_density_kg_m3 = db.Column(db.Float, nullable=False, default=7900.0)

    created_at = db.Column(db.DateTime, nullable=False, default=now_utc_plus_0330)
    updated_at = db.Column(db.DateTime, nullable=False, default=now_utc_plus_0330, onupdate=now_utc_plus_0330)

    user = db.relationship("User", backref=db.backref("custom_product_settings", uselist=False))

    def __repr__(self) -> str:
        return f"<CustomProductSettings id={self.id} user_id={self.user_id}>"

    def get_laser_meter_fee(self, thickness_mm: float) -> float:
        mp: Dict[str, Any] = self.laser_meter_fee_by_thickness_mm or {}
        try:
            key = str(int(float(thickness_mm)))
        except Exception:
            key = ""
        try:
            return float(mp.get(key, 0.0) or 0.0)
        except Exception:
            return 0.0

    def get_galvanize_price_per_kg(self, thickness_mm: float) -> float:
        mp: Dict[str, Any] = self.galvanize_price_per_kg_by_thickness_mm or {}
        try:
            key = str(int(float(thickness_mm)))
        except Exception:
            key = ""
        try:
            return float(mp.get(key, 0.0) or 0.0)
        except Exception:
            return 0.0
