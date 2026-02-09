from __future__ import annotations

import os
import math
import sqlite3
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

# =========================================================
# Paths
# =========================================================
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CONTROL_DIR = os.path.join(ROOT_DIR, "data", "control")

# کتابخانه عملیات آماده شما
LIB_DB_PATH = os.path.join(CONTROL_DIR, "production_library.sqlite")

# دیتابیس پروژه‌ها/سفارش‌ها (فاز صفر) - اینجا ساخته می‌شود
PROJECTS_DIR = os.path.join(CONTROL_DIR, "projects")
PROJECTS_DB_PATH = os.path.join(PROJECTS_DIR, "projects.sqlite")

os.makedirs(CONTROL_DIR, exist_ok=True)
os.makedirs(PROJECTS_DIR, exist_ok=True)

WORK_MIN_PER_DAY = 480  # 8 ساعت کاری


# =========================================================
# Phases config
#   phase_code -> category name in library
# =========================================================
PHASES_PROD = [
    ("31", "جوشکاری 1", True),
    ("32", "جوشکاری 2- کلاف کردن", False),
    ("33", "سندبلاست", False),
    ("34", "گالوانیزه", False),  # toggle
    ("35", "لیزر", False),
    ("36", "مونتاژ", True),
    ("37", "رنگ", False),
]
PHASE_TITLE = {p[0]: p[1] for p in PHASES_PROD}
PHASE_NEEDS_DATASET = {p[0]: p[2] for p in PHASES_PROD}


# =========================================================
# Connection helpers
# =========================================================
def _conn() -> sqlite3.Connection:
    """
    به projects.sqlite وصل می‌شویم و production_library.sqlite را به اسم lib ATTACH می‌کنیم.
    """
    if not os.path.exists(LIB_DB_PATH):
        raise RuntimeError(
            f"Library DB not found: {LIB_DB_PATH}\n"
            "فایل production_library.sqlite باید داخل data/control باشد."
        )

    conn = sqlite3.connect(PROJECTS_DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row

    conn.execute("PRAGMA foreign_keys = ON;")
    # WAL معمولاً برای همزمانی بهتره (اگر مشکلی داشت می‌تونی کامنتش کنی)
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
    except Exception:
        pass

    # attach library
    conn.execute("ATTACH DATABASE ? AS lib;", (LIB_DB_PATH,))
    return conn


def _require_library_tables(conn: sqlite3.Connection) -> None:
    need = {"categories", "datasets", "operations"}
    rows = conn.execute("SELECT name FROM lib.sqlite_master WHERE type='table';").fetchall()
    have = {r["name"] for r in rows}
    missing = sorted(list(need - have))
    if missing:
        raise RuntimeError(
            f"Library DB tables missing: {missing}. Check {LIB_DB_PATH}."
        )


# =========================================================
# Utils
# =========================================================
_PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _norm_digits(s: str) -> str:
    return (s or "").translate(_PERSIAN_DIGITS).translate(_ARABIC_DIGITS).strip()


def parse_duration_min(value: Any) -> float:
    """
    مدت زمان(min) می‌تواند:
      - 4
      - "4"
      - "4:50" => 4 دقیقه و 50 ثانیه => 4 + 50/60
    خروجی: دقیقه float
    """
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)

    s = _norm_digits(str(value))
    if not s:
        return 0.0

    if ":" in s:
        parts = s.split(":")
        if len(parts) == 2:
            try:
                m = float(parts[0] or 0)
            except Exception:
                m = 0.0
            try:
                sec = float(parts[1] or 0)
            except Exception:
                sec = 0.0
            return m + (sec / 60.0)
        try:
            return float(parts[0])
        except Exception:
            return 0.0

    try:
        return float(s)
    except Exception:
        return 0.0


def _parse_date(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    s = _norm_digits(s)
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        return None


def _date_str(d: Optional[date]) -> str:
    return d.strftime("%Y-%m-%d") if d else ""


def _days_between(a: Optional[date], b: Optional[date]) -> Optional[int]:
    if not a or not b:
        return None
    return (b - a).days


def _add_days(d: Optional[date], days: float) -> Optional[date]:
    if not d:
        return None
    try:
        return d + timedelta(days=float(days))
    except Exception:
        return d


def _ceil_workdays(total_minutes: float) -> int:
    if total_minutes <= 0:
        return 0
    return int(math.ceil(total_minutes / float(WORK_MIN_PER_DAY)))


def _compute_dates(
    start_s: str,
    end_s: str,
    duration_s: Any,
    *,
    label: str = "بازه زمانی",
) -> Tuple[bool, str, Optional[date], Optional[date], int]:
    """
    قانون:
    - start لازم است
    - یکی از end یا duration لازم است
    - اگر end خالی و duration پر => end محاسبه می‌شود
    - اگر duration خالی و end پر => duration محاسبه می‌شود
    خروجی: ok, msg, start_date, end_date, duration_days(int)
    """
    st = _parse_date(start_s)
    if not st:
        return False, f"تاریخ شروع برای {label} الزامی است.", None, None, 0

    ed = _parse_date(end_s)

    dur: Optional[int] = None
    if duration_s is not None and str(duration_s).strip() != "":
        try:
            dur = int(float(_norm_digits(str(duration_s))))
        except Exception:
            return False, f"مدت (روز) برای {label} معتبر نیست.", None, None, 0

    if not ed and dur is None:
        return False, f"برای {label} باید «تاریخ پایان» یا «مدت (روز)» وارد شود.", None, None, 0

    if not ed and dur is not None:
        ed = _add_days(st, dur)

    if ed and dur is None:
        dur = _days_between(st, ed) or 0

    if not ed:
        return False, f"تاریخ پایان برای {label} قابل محاسبه نیست.", None, None, 0

    if ed < st:
        return False, f"تاریخ پایان نمی‌تواند قبل از تاریخ شروع باشد ({label}).", None, None, 0

    return True, "ok", st, ed, int(dur or 0)


# =========================================================
# DB init (Projects only)  <<< این همون چیزیه که قبلاً ارور می‌داد
# =========================================================
def init_db() -> None:
    """
    projects.sqlite را می‌سازد/آپدیت می‌کند.
    """
    with _conn() as conn:
        _require_library_tables(conn)

        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS orders (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              order_code TEXT NOT NULL UNIQUE,
              start_date TEXT NOT NULL,
              delivery_date TEXT NOT NULL,      -- تحویل سفارش
              duration_days INTEGER NOT NULL,
              created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS products (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              order_id INTEGER NOT NULL,
              product_name TEXT NOT NULL,
              product_code TEXT NOT NULL,
              qty INTEGER NOT NULL,

              start_date TEXT NOT NULL,
              end_date TEXT NOT NULL,           -- پایان برنامه‌ریزی محصول (باید <= delivery سفارش)
              duration_days INTEGER NOT NULL,

              phase1_start TEXT DEFAULT '',
              phase1_days REAL DEFAULT 0,

              phase2_start TEXT DEFAULT '',
              phase2_days REAL DEFAULT 0,

              created_at TEXT DEFAULT (datetime('now')),
              FOREIGN KEY(order_id) REFERENCES orders(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS production_items (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              product_id INTEGER NOT NULL,
              phase_code TEXT NOT NULL,
              dataset_id INTEGER,
              operation_id INTEGER NOT NULL,
              qty INTEGER NOT NULL,
              duration_min_total REAL NOT NULL,
              seq INTEGER NOT NULL DEFAULT 1,
              created_at TEXT DEFAULT (datetime('now')),
              FOREIGN KEY(product_id) REFERENCES products(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_orders_code ON orders(order_code);
            CREATE INDEX IF NOT EXISTS idx_products_order ON products(order_id);
            CREATE INDEX IF NOT EXISTS idx_prod_items_prod_phase ON production_items(product_id, phase_code, seq);
            """
        )


def seed_defaults() -> None:
    """
    Library آماده است. اینجا چیزی seed نمی‌کنیم.
    """
    return


# =========================================================
# Library (CRUD روی production_library.sqlite از طریق ATTACH lib)
# =========================================================
def list_library() -> Dict[str, Any]:
    with _conn() as conn:
        _require_library_tables(conn)

        cats = conn.execute("SELECT * FROM lib.categories ORDER BY name;").fetchall()
        datasets = conn.execute(
            """
            SELECT d.*, c.name AS category_name
            FROM lib.datasets d
            JOIN lib.categories c ON c.id=d.category_id
            ORDER BY c.name, d.name;
            """
        ).fetchall()
        ops = conn.execute(
            """
            SELECT o.*, d.name AS dataset_name, c.name AS category_name
            FROM lib.operations o
            JOIN lib.datasets d ON d.id=o.dataset_id
            JOIN lib.categories c ON c.id=d.category_id
            ORDER BY c.name, d.name, o.id DESC;
            """
        ).fetchall()

        ops_out = []
        for r in ops:
            rr = dict(r)
            rr["duration_min"] = round(parse_duration_min(rr.get("duration_min")), 6)
            ops_out.append(rr)

        return {
            "categories": [dict(r) for r in cats],
            "datasets": [dict(r) for r in datasets],
            "operations": ops_out,
        }


def add_category(name: str) -> Tuple[bool, str]:
    name = (name or "").strip()
    if not name:
        return False, "نام کتگوری الزامی است."
    with _conn() as conn:
        try:
            conn.execute("INSERT INTO lib.categories(name) VALUES(?);", (name,))
            return True, "کتگوری اضافه شد."
        except sqlite3.IntegrityError:
            return False, "این کتگوری از قبل وجود دارد."


def rename_category(cat_id: int, new_name: str) -> Tuple[bool, str]:
    new_name = (new_name or "").strip()
    if not new_name:
        return False, "نام جدید خالی است."
    with _conn() as conn:
        try:
            conn.execute("UPDATE lib.categories SET name=? WHERE id=?;", (new_name, int(cat_id)))
            return True, "نام کتگوری تغییر کرد."
        except sqlite3.IntegrityError:
            return False, "این نام از قبل وجود دارد."


def delete_category(cat_id: int) -> Tuple[bool, str]:
    with _conn() as conn:
        try:
            conn.execute("DELETE FROM lib.categories WHERE id=?;", (int(cat_id),))
            return True, "کتگوری حذف شد."
        except sqlite3.IntegrityError:
            return False, "امکان حذف نیست (احتمالاً دیتاست/عملیات زیرمجموعه دارد)."


def add_dataset(cat_id: int, name: str) -> Tuple[bool, str]:
    name = (name or "").strip()
    if not name:
        return False, "نام دیتاست الزامی است."
    with _conn() as conn:
        try:
            conn.execute("INSERT INTO lib.datasets(category_id, name) VALUES(?,?);", (int(cat_id), name))
            return True, "دیتاست اضافه شد."
        except sqlite3.IntegrityError:
            return False, "این دیتاست در این کتگوری از قبل وجود دارد."


def rename_dataset(ds_id: int, new_name: str) -> Tuple[bool, str]:
    new_name = (new_name or "").strip()
    if not new_name:
        return False, "نام جدید خالی است."
    with _conn() as conn:
        try:
            conn.execute("UPDATE lib.datasets SET name=? WHERE id=?;", (new_name, int(ds_id)))
            return True, "نام دیتاست تغییر کرد."
        except sqlite3.IntegrityError:
            return False, "این نام در این کتگوری از قبل وجود دارد."


def delete_dataset(ds_id: int) -> Tuple[bool, str]:
    with _conn() as conn:
        try:
            conn.execute("DELETE FROM lib.datasets WHERE id=?;", (int(ds_id),))
            return True, "دیتاست حذف شد."
        except sqlite3.IntegrityError:
            return False, "امکان حذف نیست (احتمالاً عملیات زیرمجموعه دارد)."


def add_operation(ds_id: int, payload: Dict[str, Any]) -> Tuple[bool, str]:
    op_name = (payload.get("op_name") or "").strip()
    op_desc = (payload.get("op_desc") or "").strip()
    duration = payload.get("duration_min")
    operators = payload.get("operators_count")
    notes = (payload.get("notes") or "").strip()

    if not op_name or not op_desc:
        return False, "نام عملیات و شرح عملیات الزامی است."
    if duration is None or str(duration).strip() == "":
        return False, "مدت زمان(min) الزامی است."
    if operators is None or str(operators).strip() == "":
        return False, "تعداد اپراتور الزامی است."

    dur_min = parse_duration_min(duration)
    try:
        ops_count = int(_norm_digits(str(operators)))
    except Exception:
        ops_count = 0
    if ops_count <= 0:
        return False, "تعداد اپراتور باید عدد معتبر باشد."

    with _conn() as conn:
        conn.execute(
            """
            INSERT INTO lib.operations(dataset_id, op_name, op_desc, duration_min, operators_count, notes)
            VALUES(?,?,?,?,?,?);
            """,
            (int(ds_id), op_name, op_desc, float(dur_min), int(ops_count), notes),
        )
        return True, "عملیات اضافه شد."


def update_operation(op_id: int, payload: Dict[str, Any]) -> Tuple[bool, str]:
    op_name = (payload.get("op_name") or "").strip()
    op_desc = (payload.get("op_desc") or "").strip()
    duration = payload.get("duration_min")
    operators = payload.get("operators_count")
    notes = (payload.get("notes") or "").strip()

    if not op_name or not op_desc:
        return False, "نام عملیات و شرح عملیات الزامی است."
    if duration is None or str(duration).strip() == "":
        return False, "مدت زمان(min) الزامی است."
    if operators is None or str(operators).strip() == "":
        return False, "تعداد اپراتور الزامی است."

    dur_min = parse_duration_min(duration)
    try:
        ops_count = int(_norm_digits(str(operators)))
    except Exception:
        ops_count = 0
    if ops_count <= 0:
        return False, "تعداد اپراتور باید عدد معتبر باشد."

    with _conn() as conn:
        conn.execute(
            """
            UPDATE lib.operations
            SET op_name=?, op_desc=?, duration_min=?, operators_count=?, notes=?
            WHERE id=?;
            """,
            (op_name, op_desc, float(dur_min), int(ops_count), notes, int(op_id)),
        )
        return True, "عملیات ویرایش شد."


def delete_operation(op_id: int) -> Tuple[bool, str]:
    with _conn() as conn:
        conn.execute("DELETE FROM lib.operations WHERE id=?;", (int(op_id),))
        return True, "عملیات حذف شد."


def list_operations_for_dataset(ds_id: int) -> List[Dict[str, Any]]:
    with _conn() as conn:
        rows = conn.execute(
            """
            SELECT id, op_name, op_desc, duration_min, operators_count, notes
            FROM lib.operations
            WHERE dataset_id=?
            ORDER BY id DESC;
            """,
            (int(ds_id),),
        ).fetchall()

        out: List[Dict[str, Any]] = []
        for r in rows:
            rr = dict(r)
            rr["duration_min"] = round(parse_duration_min(rr.get("duration_min")), 6)
            out.append(rr)
        return out


def list_datasets_for_phase(phase_code: str) -> List[Dict[str, Any]]:
    phase_code = str(phase_code)
    cat_name = PHASE_TITLE.get(phase_code)
    if not cat_name:
        return []
    with _conn() as conn:
        rows = conn.execute(
            """
            SELECT d.id, d.name
            FROM lib.datasets d
            JOIN lib.categories c ON c.id=d.category_id
            WHERE c.name=?
            ORDER BY d.name;
            """,
            (cat_name,),
        ).fetchall()
        return [dict(r) for r in rows]


def _dataset_belongs_to_phase(conn: sqlite3.Connection, dataset_id: int, phase_code: str) -> bool:
    cat_name = PHASE_TITLE.get(str(phase_code))
    if not cat_name:
        return False
    r = conn.execute(
        """
        SELECT 1
        FROM lib.datasets d
        JOIN lib.categories c ON c.id=d.category_id
        WHERE d.id=? AND c.name=?;
        """,
        (int(dataset_id), cat_name),
    ).fetchone()
    return bool(r)


def _default_dataset_for_phase(conn: sqlite3.Connection, phase_code: str) -> Optional[int]:
    cat_name = PHASE_TITLE.get(str(phase_code))
    if not cat_name:
        return None
    r = conn.execute(
        """
        SELECT d.id
        FROM lib.datasets d
        JOIN lib.categories c ON c.id=d.category_id
        WHERE c.name=?
        ORDER BY d.id
        LIMIT 1;
        """,
        (cat_name,),
    ).fetchone()
    return int(r["id"]) if r else None


# =========================================================
# Orders / Products
# =========================================================
def list_orders(search: str = "") -> List[Dict[str, Any]]:
    s = (search or "").strip()
    with _conn() as conn:
        if s:
            rows = conn.execute(
                """
                SELECT o.*,
                       (SELECT COUNT(*) FROM products p WHERE p.order_id=o.id) AS product_count
                FROM orders o
                WHERE o.order_code LIKE ?
                ORDER BY o.id DESC;
                """,
                (f"%{s}%",),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT o.*,
                       (SELECT COUNT(*) FROM products p WHERE p.order_id=o.id) AS product_count
                FROM orders o
                ORDER BY o.id DESC;
                """
            ).fetchall()

        today = date.today()
        out: List[Dict[str, Any]] = []
        for r in rows:
            dd = _parse_date(r["delivery_date"])
            remaining = _days_between(today, dd) if dd else None
            out.append({**dict(r), "remaining_days": remaining})
        return out


def create_order(
    order_code: str,
    start_date: str,
    delivery_date: str,
    duration_days: Any,
    products: List[Dict[str, Any]],
) -> Tuple[bool, str]:
    order_code = (order_code or "").strip()
    if not order_code:
        return False, "کد سفارش الزامی است."

    ok, msg, osd, odd, odur = _compute_dates(start_date, delivery_date, duration_days, label="سفارش")
    if not ok:
        return False, msg

    if not products:
        return False, "حداقل یک محصول باید وارد شود."

    clean_products: List[Dict[str, Any]] = []
    for p in products:
        name = (p.get("product_name") or "").strip()
        code = (p.get("product_code") or "").strip()
        qty = p.get("qty")

        if not name or not code:
            return False, "برای همه محصولات: نام محصول و کد محصول الزامی است."

        try:
            qty_i = int(_norm_digits(str(qty)))
        except Exception:
            qty_i = 0
        if qty_i <= 0:
            return False, f"تعداد محصول برای «{name}» باید عدد معتبر باشد."

        ps = (p.get("start_date") or "").strip()
        pe = (p.get("end_date") or p.get("due_date") or "").strip()
        pdur = p.get("duration_days")

        if not ps:
            ps = _date_str(osd)

        okp, msgp, p_sd, p_ed, p_dur = _compute_dates(ps, pe, pdur, label=f"محصول «{name}»")
        if not okp:
            return False, msgp

        # شرط کلیدی: پایان محصول <= تحویل سفارش
        if odd and p_ed and p_ed > odd:
            return False, f"پایان محصول «{name}» نباید بعد از تاریخ تحویل سفارش باشد."

        clean_products.append(
            {
                "product_name": name,
                "product_code": code,
                "qty": qty_i,
                "start_date": _date_str(p_sd),
                "end_date": _date_str(p_ed),
                "duration_days": int(p_dur),
            }
        )

    with _conn() as conn:
        try:
            conn.execute(
                "INSERT INTO orders(order_code, start_date, delivery_date, duration_days) VALUES(?,?,?,?);",
                (order_code, _date_str(osd), _date_str(odd), int(odur)),
            )
        except sqlite3.IntegrityError:
            return False, "این کد سفارش از قبل وجود دارد."

        order_id = int(conn.execute("SELECT last_insert_rowid() AS id;").fetchone()["id"])

        for cp in clean_products:
            conn.execute(
                """
                INSERT INTO products(
                  order_id, product_name, product_code, qty,
                  start_date, end_date, duration_days,
                  phase1_start, phase1_days,
                  phase2_start, phase2_days
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?);
                """,
                (
                    order_id,
                    cp["product_name"],
                    cp["product_code"],
                    cp["qty"],
                    cp["start_date"],
                    cp["end_date"],
                    cp["duration_days"],
                    "",
                    0,
                    "",
                    0,
                ),
            )

    return True, "سفارش با موفقیت ایجاد شد."


def get_order(order_code: str) -> Optional[Dict[str, Any]]:
    with _conn() as conn:
        o = conn.execute(
            "SELECT * FROM orders WHERE order_code=?;",
            ((order_code or "").strip(),),
        ).fetchone()
        if not o:
            return None

        products = conn.execute(
            "SELECT * FROM products WHERE order_id=? ORDER BY id;",
            (int(o["id"]),),
        ).fetchall()

        out_products = []
        for p in products:
            sch = calc_product_schedule(int(p["id"]))
            out_products.append({**dict(p), "schedule": sch})

        return {**dict(o), "products": out_products}


def get_product(product_id: int) -> Optional[Dict[str, Any]]:
    with _conn() as conn:
        p = conn.execute(
            """
            SELECT p.*, o.order_code, o.delivery_date AS order_delivery_date
            FROM products p
            JOIN orders o ON o.id=p.order_id
            WHERE p.id=?;
            """,
            (int(product_id),),
        ).fetchone()
        return dict(p) if p else None


def update_product_phase0(product_id: int, payload: Dict[str, Any]) -> Tuple[bool, str]:
    name = (payload.get("product_name") or "").strip()
    code = (payload.get("product_code") or "").strip()
    qty = payload.get("qty")

    start_s = (payload.get("start_date") or "").strip()
    # سازگاری با نام‌های مختلف
    end_s = (
        (payload.get("end_date") or payload.get("due_date") or payload.get("delivery_date") or "").strip()
    )
    dur_s = payload.get("duration_days")

    if not name or not code:
        return False, "نام محصول و کد محصول الزامی است."

    try:
        qty_i = int(_norm_digits(str(qty)))
    except Exception:
        qty_i = 0
    if qty_i <= 0:
        return False, "تعداد محصول باید عدد معتبر باشد."

    ok, msg, st, ed, dur = _compute_dates(start_s, end_s, dur_s, label="محصول")
    if not ok:
        return False, msg

    with _conn() as conn:
        # شرط: پایان محصول <= تحویل سفارش
        od = conn.execute(
            """
            SELECT o.delivery_date
            FROM products p JOIN orders o ON o.id=p.order_id
            WHERE p.id=?;
            """,
            (int(product_id),),
        ).fetchone()
        order_delivery = _parse_date(od["delivery_date"]) if od else None
        if order_delivery and ed and ed > order_delivery:
            return False, "پایان محصول نباید بعد از تاریخ تحویل سفارش باشد."

        old = conn.execute("SELECT qty FROM products WHERE id=?;", (int(product_id),)).fetchone()
        old_qty = int(old["qty"]) if old else qty_i

        conn.execute(
            """
            UPDATE products
            SET product_name=?, product_code=?, qty=?,
                start_date=?, end_date=?, duration_days=?
            WHERE id=?;
            """,
            (name, code, int(qty_i), _date_str(st), _date_str(ed), int(dur), int(product_id)),
        )

        # اگر qty تغییر کرد => duration_min_total آیتم‌های تولید دوباره محاسبه شود
        if old_qty != qty_i:
            items = conn.execute(
                """
                SELECT pi.id, o.duration_min AS per_unit
                FROM production_items pi
                JOIN lib.operations o ON o.id=pi.operation_id
                WHERE pi.product_id=?;
                """,
                (int(product_id),),
            ).fetchall()

            for it in items:
                per_unit = parse_duration_min(it["per_unit"])
                total = float(per_unit) * float(qty_i)
                conn.execute(
                    "UPDATE production_items SET qty=?, duration_min_total=? WHERE id=?;",
                    (int(qty_i), float(total), int(it["id"])),
                )

    return True, "فاز 0 بروزرسانی شد."


def update_phase12(product_id: int, phase: int, start_s: str, days_val: Any) -> Tuple[bool, str]:
    start = _parse_date(start_s)
    if not start:
        return False, "تاریخ ورود الزامی است."
    if days_val is None or str(days_val).strip() == "":
        return False, "مدت زمان (روز) الزامی است."
    try:
        days_f = float(_norm_digits(str(days_val)))
    except Exception:
        return False, "مدت زمان معتبر نیست."

    if days_f < 0:
        return False, "مدت زمان نمی‌تواند منفی باشد."

    col_start = "phase1_start" if phase == 1 else "phase2_start"
    col_days = "phase1_days" if phase == 1 else "phase2_days"

    with _conn() as conn:
        conn.execute(
            f"UPDATE products SET {col_start}=?, {col_days}=? WHERE id=?;",
            (_date_str(start), float(days_f), int(product_id)),
        )

    return True, f"فاز {phase} بروزرسانی شد."


# =========================================================
# Production items (Phase 3.*)
# =========================================================
def add_production_item(
    product_id: int,
    phase_code: str,
    operation_id: int,
    dataset_id: Optional[int] = None,
) -> Tuple[bool, str]:
    phase_code = str(phase_code)
    if phase_code not in PHASE_TITLE:
        return False, "فاز نامعتبر است."
    if phase_code == "34":
        return False, "گالوانیزه از طریق تیک فعال/غیرفعال می‌شود."

    with _conn() as conn:
        p = conn.execute("SELECT qty FROM products WHERE id=?;", (int(product_id),)).fetchone()
        if not p:
            return False, "محصول یافت نشد."
        qty_i = int(p["qty"])

        op = conn.execute(
            "SELECT id, dataset_id, duration_min FROM lib.operations WHERE id=?;",
            (int(operation_id),),
        ).fetchone()
        if not op:
            return False, "عملیات یافت نشد."

        op_ds = int(op["dataset_id"])
        ds_id = int(dataset_id) if dataset_id else op_ds

        # اگر این فاز نیاز به انتخاب دیتاست دارد (مثل جوشکاری 1 و مونتاژ)
        if PHASE_NEEDS_DATASET.get(phase_code, False):
            if not dataset_id:
                return False, "انتخاب زیرکتگوری (دیتاست) الزامی است."
            if not _dataset_belongs_to_phase(conn, ds_id, phase_code):
                return False, "این دیتاست مربوط به این فاز نیست."

        r = conn.execute(
            """
            SELECT COALESCE(MAX(seq),0)+1 AS nx
            FROM production_items
            WHERE product_id=? AND phase_code=?;
            """,
            (int(product_id), phase_code),
        ).fetchone()
        seq = int(r["nx"]) if r else 1

        per_unit = parse_duration_min(op["duration_min"])
        total = float(per_unit) * float(qty_i)

        conn.execute(
            """
            INSERT INTO production_items(product_id, phase_code, dataset_id, operation_id, qty, duration_min_total, seq)
            VALUES(?,?,?,?,?,?,?);
            """,
            (int(product_id), phase_code, int(ds_id), int(operation_id), int(qty_i), float(total), int(seq)),
        )

    return True, "عملیات به فاز اضافه شد."


def delete_production_item(product_id: int, item_id: int) -> Tuple[bool, str]:
    with _conn() as conn:
        conn.execute(
            "DELETE FROM production_items WHERE id=? AND product_id=?;",
            (int(item_id), int(product_id)),
        )
    return True, "آیتم حذف شد."


def move_production_item(product_id: int, item_id: int, direction: str) -> Tuple[bool, str]:
    direction = (direction or "").lower()
    if direction not in ("up", "down"):
        return False, "جهت نامعتبر است."

    with _conn() as conn:
        it = conn.execute(
            "SELECT id, phase_code, seq FROM production_items WHERE id=? AND product_id=?;",
            (int(item_id), int(product_id)),
        ).fetchone()
        if not it:
            return False, "آیتم یافت نشد."

        phase_code = str(it["phase_code"])
        seq = int(it["seq"])

        if direction == "up":
            other = conn.execute(
                """
                SELECT id, seq FROM production_items
                WHERE product_id=? AND phase_code=? AND seq < ?
                ORDER BY seq DESC LIMIT 1;
                """,
                (int(product_id), phase_code, seq),
            ).fetchone()
        else:
            other = conn.execute(
                """
                SELECT id, seq FROM production_items
                WHERE product_id=? AND phase_code=? AND seq > ?
                ORDER BY seq ASC LIMIT 1;
                """,
                (int(product_id), phase_code, seq),
            ).fetchone()

        if not other:
            return True, "جابه‌جایی لازم نیست."

        conn.execute("UPDATE production_items SET seq=? WHERE id=?;", (int(other["seq"]), int(it["id"])))
        conn.execute("UPDATE production_items SET seq=? WHERE id=?;", (int(seq), int(other["id"])))

    return True, "ترتیب بروزرسانی شد."


def set_galvanize_enabled(product_id: int, enabled: bool) -> Tuple[bool, str]:
    with _conn() as conn:
        if not enabled:
            conn.execute(
                "DELETE FROM production_items WHERE product_id=? AND phase_code='34';",
                (int(product_id),),
            )
            return True, "گالوانیزه غیرفعال شد."

        exists = conn.execute(
            "SELECT COUNT(*) AS c FROM production_items WHERE product_id=? AND phase_code='34';",
            (int(product_id),),
        ).fetchone()
        if exists and int(exists["c"]) > 0:
            return True, "گالوانیزه فعال است."

        p = conn.execute("SELECT qty FROM products WHERE id=?;", (int(product_id),)).fetchone()
        if not p:
            return False, "محصول یافت نشد."
        qty_i = int(p["qty"])

        ds_id = _default_dataset_for_phase(conn, "34")
        if not ds_id:
            return False, "دیتاست گالوانیزه در Library پیدا نشد."

        op = conn.execute(
            "SELECT id, duration_min FROM lib.operations WHERE dataset_id=? ORDER BY id LIMIT 1;",
            (int(ds_id),),
        ).fetchone()
        if not op:
            return False, "عملیات گالوانیزه موجود نیست."

        per_unit = parse_duration_min(op["duration_min"])
        total = float(per_unit) * float(qty_i)

        r = conn.execute(
            "SELECT COALESCE(MAX(seq),0)+1 AS nx FROM production_items WHERE product_id=? AND phase_code='34';",
            (int(product_id),),
        ).fetchone()
        seq = int(r["nx"]) if r else 1

        conn.execute(
            """
            INSERT INTO production_items(product_id, phase_code, dataset_id, operation_id, qty, duration_min_total, seq)
            VALUES(?,?,?,?,?,?,?);
            """,
            (int(product_id), "34", int(ds_id), int(op["id"]), int(qty_i), float(total), int(seq)),
        )

        return True, "گالوانیزه فعال شد."


# =========================================================
# Scheduling
# =========================================================
def calc_product_schedule(product_id: int) -> Dict[str, Any]:
    p = get_product(product_id)
    if not p:
        return {}

    start = _parse_date(p.get("start_date"))
    end = _parse_date(p.get("end_date"))
    qty = int(p.get("qty") or 0)

    # فاز 1
    ph1_s = _parse_date(p.get("phase1_start")) or start
    ph1_days = float(p.get("phase1_days") or 0)
    ph1_e = _add_days(ph1_s, ph1_days)

    # فاز 2
    ph2_s = _parse_date(p.get("phase2_start")) or ph1_e or start
    ph2_days = float(p.get("phase2_days") or 0)
    ph2_e = _add_days(ph2_s, ph2_days)

    prod_start = ph2_e or ph2_s or ph1_e or start

    with _conn() as conn:
        items = conn.execute(
            """
            SELECT pi.*,
                   o.op_name, o.op_desc,
                   o.duration_min AS duration_min_raw,
                   o.operators_count,
                   d.name AS dataset_name,
                   c.name AS category_name
            FROM production_items pi
            JOIN lib.operations o ON o.id=pi.operation_id
            LEFT JOIN lib.datasets d ON d.id=pi.dataset_id
            LEFT JOIN lib.categories c ON c.id=d.category_id
            WHERE pi.product_id=?
            ORDER BY pi.phase_code, pi.seq;
            """,
            (int(product_id),),
        ).fetchall()

    items_list: List[Dict[str, Any]] = []
    for r in items:
        rr = dict(r)
        rr["duration_min"] = round(parse_duration_min(rr.get("duration_min_raw")), 6)
        rr.pop("duration_min_raw", None)
        items_list.append(rr)

    total_min = sum(float(r.get("duration_min_total") or 0) for r in items_list)
    prod_days = _ceil_workdays(total_min)
    prod_end = _add_days(prod_start, prod_days)

    late = bool(end and prod_end and prod_end > end)

    by_phase: Dict[str, Dict[str, Any]] = {
        code: {
            "phase_code": code,
            "title": title,
            "needs_dataset": needs_ds,
            "items": [],
            "total_min": 0.0,
            "work_days": 0,
        }
        for code, title, needs_ds in PHASES_PROD
    }

    for it in items_list:
        pc = str(it.get("phase_code"))
        if pc in by_phase:
            by_phase[pc]["items"].append(it)
            by_phase[pc]["total_min"] += float(it.get("duration_min_total") or 0)

    for pc in by_phase:
        by_phase[pc]["work_days"] = _ceil_workdays(by_phase[pc]["total_min"])

    return {
        "qty": qty,
        "phase1_start": _date_str(ph1_s),
        "phase1_days": ph1_days,
        "phase1_end": _date_str(ph1_e),
        "phase2_start": _date_str(ph2_s),
        "phase2_days": ph2_days,
        "phase2_end": _date_str(ph2_e),
        "prod_start": _date_str(prod_start),
        "prod_total_min": round(total_min, 2),
        "prod_work_days": prod_days,
        "prod_end": _date_str(prod_end),
        "late": late,
        "end_date": _date_str(end),
        "by_phase": by_phase,
        "items_all": items_list,
    }
