import streamlit as st
import pandas as pd
from datetime import date, datetime, timedelta
from pathlib import Path
import base64

from sqlalchemy import (
    create_engine, Column, Integer, String, Date, DateTime, Float,
    ForeignKey, Text, text
)
from sqlalchemy.orm import declarative_base, sessionmaker, relationship


# =========================
# Jalali
# =========================
try:
    import jdatetime
    JDT_AVAILABLE = True
except Exception:
    JDT_AVAILABLE = False


# =========================
# Streamlit config
# =========================
st.set_page_config(
    page_title="سامانه گزارش‌دهی پشتیبان فروش",
    layout="wide",
    initial_sidebar_state="collapsed"
)


# =========================
# Query Params Helpers (Compat)
# =========================
def qp_get(key: str, default=None):
    if hasattr(st, "query_params"):
        params = st.query_params
        v = params.get(key, None)
        if v is None:
            return default
        if isinstance(v, list):
            return v[0] if v else default
        return v
    else:
        params = st.experimental_get_query_params()
        return (params.get(key, [default])[0])


def qp_set(**kwargs):
    # keep existing
    if hasattr(st, "query_params"):
        st.query_params.update(kwargs)
    else:
        st.experimental_set_query_params(**kwargs)


# =========================
# Flash Messages (NO flicker)
# =========================
def flash(kind: str, msg: str):
    st.session_state["_flash"] = (kind, msg)

def show_flash():
    data = st.session_state.pop("_flash", None)
    if not data:
        return
    kind, msg = data
    if kind == "success":
        st.success(msg)
    elif kind == "error":
        st.error(msg)
    else:
        st.info(msg)


# =========================
# Database
# =========================
Base = declarative_base()


class Customer(Base):
    __tablename__ = "customers"
    id = Column(Integer, primary_key=True)
    name = Column(String(200), nullable=False)
    province = Column(String(100), nullable=True)
    city = Column(String(100), nullable=True)
    phone = Column(String(60), nullable=True)
    created_at = Column(DateTime, default=datetime.now)

    contacts = relationship("Contact", back_populates="customer", cascade="all, delete-orphan")
    projects = relationship("Project", back_populates="customer", cascade="all, delete-orphan")
    meetings = relationship("Meeting", back_populates="customer", cascade="all, delete-orphan")
    purchases = relationship("Purchase", back_populates="customer", cascade="all, delete-orphan")


class Contact(Base):
    __tablename__ = "contacts"
    id = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    full_name = Column(String(200), nullable=False)
    role = Column(String(120), nullable=True)
    phone = Column(String(60), nullable=True)

    customer = relationship("Customer", back_populates="contacts")


class Project(Base):
    __tablename__ = "projects"
    id = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    name = Column(String(200), nullable=False)
    address = Column(Text, nullable=True)
    area = Column(Float, nullable=True)
    volume = Column(Float, nullable=True)
    estimated_qty = Column(Float, nullable=True)
    created_at = Column(DateTime, default=datetime.now)

    customer = relationship("Customer", back_populates="projects")
    reports = relationship("DailyReport", back_populates="project", cascade="all, delete-orphan")


class DailyReport(Base):
    __tablename__ = "daily_reports"
    id = Column(Integer, primary_key=True)

    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True)
    contact_id = Column(Integer, ForeignKey("contacts.id"), nullable=True)

    product = Column(String(250), nullable=True)
    result = Column(Text, nullable=True)
    followup_date = Column(Date, nullable=True)

    status = Column(String(50), nullable=True)
    priority = Column(String(20), nullable=True)
    created_at = Column(DateTime, default=datetime.now)

    project = relationship("Project", back_populates="reports")


class Meeting(Base):
    __tablename__ = "meetings"
    id = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    meet_date = Column(Date, nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.now)

    customer = relationship("Customer", back_populates="meetings")


class Purchase(Base):
    __tablename__ = "purchases"
    id = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    purchase_date = Column(Date, nullable=True)
    amount = Column(Float, nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.now)

    customer = relationship("Customer", back_populates="purchases")


ENGINE = create_engine("sqlite:///sales_support.db", echo=False, future=True)
SessionLocal = sessionmaker(bind=ENGINE)


def init_db():
    Base.metadata.create_all(ENGINE)


def ensure_migrations():
    """Add missing columns if DB already existed."""
    with ENGINE.connect() as conn:
        cols = conn.execute(text("PRAGMA table_info(daily_reports)")).fetchall()
        col_names = {c[1] for c in cols}

        if "status" not in col_names:
            conn.execute(text("ALTER TABLE daily_reports ADD COLUMN status TEXT"))
        if "priority" not in col_names:
            conn.execute(text("ALTER TABLE daily_reports ADD COLUMN priority TEXT"))

        conn.commit()


init_db()
ensure_migrations()


# =========================
# Helpers
# =========================
MONTH_NAMES = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
               "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]

WEEKDAY_LABELS = ["ش", "ی", "د", "س", "چ", "پ", "ج"]  # Sat..Fri

STATUS_OPTIONS = ["در انتظار", "انجام شد", "لغو شد"]
PRIORITY_OPTIONS = ["عادی", "مهم", "فوری"]


def g2j_str(g: date) -> str:
    if not g:
        return ""
    if not JDT_AVAILABLE:
        return g.isoformat()
    j = jdatetime.date.fromgregorian(date=g)
    return f"{j.year:04d}/{j.month:02d}/{j.day:02d}"


def j2g(jy: int, jm: int, jd: int) -> date:
    if not JDT_AVAILABLE:
        return date.today()
    return jdatetime.date(jy, jm, jd).togregorian()


def days_in_jmonth(jy: int, jm: int) -> int:
    if not JDT_AVAILABLE:
        return 30
    dim = jdatetime.j_days_in_month[jm - 1]
    if jm == 12 and jdatetime.date(jy, 1, 1).isleap():
        dim = 30
    return dim


def _file_to_base64(path: str):
    p = Path(path)
    if not p.exists():
        return None
    return base64.b64encode(p.read_bytes()).decode("utf-8")


def normalize_report_fields(status: str | None, priority: str | None):
    s = (status or "در انتظار").strip()
    if s not in STATUS_OPTIONS:
        s = "در انتظار"
    p = (priority or "عادی").strip()
    if p not in PRIORITY_OPTIONS:
        p = "عادی"
    return s, p


def week_range_saturday(today_g: date):
    shift = (today_g.weekday() + 2) % 7
    start = today_g - timedelta(days=shift)
    end = start + timedelta(days=6)
    return start, end


def get_maps(session):
    cust_map = {c.id: c.name for c in session.query(Customer).all()}
    proj_map = {p.id: p.name for p in session.query(Project).all()}
    cont_map = {ct.id: ct.full_name for ct in session.query(Contact).all()}
    return cust_map, proj_map, cont_map


def get_reports_in_range(session, start_g: date, end_g: date):
    return session.query(DailyReport).filter(
        DailyReport.followup_date != None,
        DailyReport.followup_date >= start_g,
        DailyReport.followup_date <= end_g
    ).order_by(DailyReport.followup_date.asc(), DailyReport.created_at.desc()).all()


def build_items(session, rows):
    cust_map, proj_map, cont_map = get_maps(session)
    items = []
    for r in rows:
        s, p = normalize_report_fields(r.status, r.priority)
        items.append({
            "id": r.id,
            "date_g": r.followup_date,
            "jalali": g2j_str(r.followup_date),
            "customer": cust_map.get(r.customer_id, ""),
            "project": proj_map.get(r.project_id, "") if r.project_id else "",
            "contact": cont_map.get(r.contact_id, "") if r.contact_id else "",
            "product": r.product or "",
            "status": s,
            "priority": p,
            "result": r.result or ""
        })
    return items


def filter_items(items, q="", status="همه", priority="همه"):
    q = (q or "").strip().lower()
    out = []
    for x in items:
        if status != "همه" and x["status"] != status:
            continue
        if priority != "همه" and x["priority"] != priority:
            continue
        if q:
            blob = f"{x['customer']} {x['project']} {x['contact']} {x['product']} {x['result']}".lower()
            if q not in blob:
                continue
        out.append(x)
    return out


def items_to_df(items, trim_note=True):
    if not items:
        return pd.DataFrame()
    rows = []
    for x in items:
        note = x["result"]
        if trim_note and len(note) > 150:
            note = note[:150] + "…"
        rows.append({
            "ID": x["id"],
            "تاریخ پیگیری": x["jalali"],
            "مشتری": x["customer"],
            "پروژه": x["project"],
            "شخص": x["contact"],
            "محصول": x["product"],
            "وضعیت": x["status"],
            "اولویت": x["priority"],
            "نتیجه": note
        })
    return pd.DataFrame(rows)


def apply_inline_updates(session, edited_df: pd.DataFrame, original_df: pd.DataFrame):
    if edited_df is None or original_df is None or edited_df.empty:
        return 0
    try:
        edited_df["ID"] = edited_df["ID"].astype(int)
        original_df["ID"] = original_df["ID"].astype(int)
    except Exception:
        return 0

    orig_map = original_df.set_index("ID")[["وضعیت", "اولویت"]].to_dict("index")
    changed = 0

    for _, row in edited_df.iterrows():
        rid = int(row["ID"])
        new_s = str(row.get("وضعیت", "در انتظار"))
        new_p = str(row.get("اولویت", "عادی"))
        new_s, new_p = normalize_report_fields(new_s, new_p)

        old = orig_map.get(rid)
        if not old:
            continue

        if old["وضعیت"] != new_s or old["اولویت"] != new_p:
            rep = session.query(DailyReport).filter(DailyReport.id == rid).first()
            if rep:
                rep.status = new_s
                rep.priority = new_p
                changed += 1

    if changed:
        session.commit()
    return changed


def editable_reports_table(session, items, key_prefix="tbl"):
    if not items:
        st.markdown("""
<div class="bg-white/60 border border-slate-200 rounded-2xl p-4 shadow-sm text-slate-600 text-sm">
  موردی برای نمایش نیست.
</div>
""", unsafe_allow_html=True)
        return

    base_df = items_to_df(items, trim_note=True)

    edited_df = st.data_editor(
        base_df,
        key=f"{key_prefix}_editor",
        hide_index=True,
        use_container_width=True,
        column_config={
            "ID": st.column_config.NumberColumn("ID", disabled=True),
            "وضعیت": st.column_config.SelectboxColumn("وضعیت", options=STATUS_OPTIONS, required=True),
            "اولویت": st.column_config.SelectboxColumn("اولویت", options=PRIORITY_OPTIONS, required=True),
            "نتیجه": st.column_config.TextColumn("نتیجه", disabled=True),
        },
        disabled=["تاریخ پیگیری", "مشتری", "پروژه", "شخص", "محصول", "نتیجه"]
    )

    colA, colB = st.columns([1, 3])
    with colA:
        if st.button("💾 اعمال تغییرات", key=f"{key_prefix}_save"):
            changed = apply_inline_updates(session, edited_df, base_df)
            if changed:
                flash("success", f"✅ {changed} مورد بروزرسانی شد")
                st.rerun()
            else:
                flash("info", "تغییری برای ذخیره وجود ندارد.")
                st.rerun()


def jalali_dropdown_picker(key_prefix: str, default_g: date):
    """Dropdown Jalali Date Picker (NO date_input UI)."""
    if not JDT_AVAILABLE:
        return st.date_input("تاریخ", value=default_g, key=f"{key_prefix}_fallback")

    jd = jdatetime.date.fromgregorian(date=default_g)
    current_jy = jdatetime.date.today().year

    years = list(range(current_jy - 4, current_jy + 5))
    months = list(range(1, 13))

    c1, c2, c3 = st.columns([1, 1.7, 1])
    with c1:
        jy = st.selectbox("سال", years, index=years.index(jd.year), key=f"{key_prefix}_jy")
    with c2:
        month_labels = [f"{m:02d} - {MONTH_NAMES[m-1]}" for m in months]
        jm_label = st.selectbox("ماه", month_labels, index=jd.month - 1, key=f"{key_prefix}_jm")
        jm = int(jm_label.split(" - ")[0])
    with c3:
        dim = days_in_jmonth(jy, jm)
        days = list(range(1, dim + 1))
        day_idx = min(jd.day, dim) - 1
        jday = st.selectbox("روز", days, index=day_idx, key=f"{key_prefix}_jd")

    try:
        return jdatetime.date(jy, jm, jday).togregorian()
    except Exception:
        return default_g


# =========================
# UI Injection (from your base.html)
# =========================
def inject_base_style(
    bg_path="static/img/bck.jpg",
    logo_url="https://www.ramnoor.com/Portals/0/logo.png",
    username="Omid",
    role="sales_support",
    active_view="dashboard"
):
    bg_b64 = _file_to_base64(bg_path)
    bg_css = ""
    if bg_b64:
        bg_css = f""".fluid-bg{{ background-image:url("data:image/jpg;base64,{bg_b64}"); }}"""
    else:
        bg_css = """.fluid-bg{ background-image:none; background-color:#f8fafc; }"""

    # ✅ EXACT base.html links
    st.markdown("""
<script src="https://cdn.tailwindcss.com"></script>
<link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css" rel="stylesheet">
<link href="https://cdn.jsdelivr.net/gh/rastikerdar/vazirmatn@v33.003/Vazirmatn-font-face.css" rel="stylesheet" type="text/css" />
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&display=swap" rel="stylesheet">
""", unsafe_allow_html=True)

    st.markdown(f"""
<style>
  *{{ box-sizing:border-box; }}

  :root{{
    --ink-0:#0f172a; --ink-1:#334155; --muted:#64748b;
    --accent:#4f46e5;
    --stroke: rgba(15, 23, 42, 0.12);
    --stroke-soft: rgba(15, 23, 42, 0.07);
    --shadow-sm: 0 10px 30px -22px rgba(2, 6, 23, 0.22);
    --shadow-md: 0 18px 50px -30px rgba(2, 6, 23, 0.30);
    --hdr-a: rgba(226, 232, 240, 0.82);
    --hdr-b: rgba(203, 213, 225, 0.76);
    --hdr-border: rgba(15, 23, 42, 0.14);
    --dock-btn-size: 40px;
    --dock-icon-size: 18px;
    --hdr-max: 1280px;
    --hdr-gutter: 32px;
  }}

  @media (max-width: 420px){{
    :root{{
      --dock-btn-size: 36px;
      --dock-icon-size: 16px;
      --hdr-gutter: 24px;
    }}
  }}

  /* Kill Streamlit chrome */
  #MainMenu {{visibility:hidden;}}
  footer {{visibility:hidden;}}
  [data-testid="stSidebar"] {{display:none !important;}}
  [data-testid="stHeader"] {{display:none !important;}}

  html, body{{
    margin:0; padding:0;
    direction:rtl;
    text-align:right;
    background:#f8fafc;
  }}

  .stApp{{
    font-family:'Vazirmatn','Inter',sans-serif !important;
    color:var(--ink-1);
    background:#f8fafc;
  }}

  /* Background */
  .fluid-bg{{
    position:fixed; inset:0;
    z-index:-10;
    overflow:hidden;
    background-size:cover;
    background-position:center;
    background-repeat:no-repeat;
    background-color:#f8fafc;
    transform: translateZ(0);
  }}
  {bg_css}

  .fluid-bg::after{{
    content:"";
    position:absolute;
    inset:0;
    pointer-events:none;
    background:
      radial-gradient(120% 80% at 50% 0%,
        rgba(255,255,255,0.68) 0%,
        rgba(255,255,255,0.26) 55%,
        rgba(255,255,255,0.12) 100%),
      linear-gradient(180deg,
        rgba(248,250,252,0.72) 0%,
        rgba(248,250,252,0.55) 55%,
        rgba(248,250,252,0.70) 100%);
  }}

  /* Container */
  .block-container{{
    width: min(var(--hdr-max), calc(100% - var(--hdr-gutter)));
    margin-inline:auto;
    padding-top: 1.6rem;
    padding-bottom: 2.2rem;
  }}

  /* Header Glass */
  .header-glass{{
    height:78px;
    background: linear-gradient(180deg, var(--hdr-a), var(--hdr-b));
    border-bottom: 1px solid var(--hdr-border);
    position:sticky;
    top:0;
    z-index:50;
    box-shadow: var(--shadow-sm);
    overflow:hidden;
    padding:0;
  }}

  .header-inner{{
    width: min(var(--hdr-max), calc(100% - var(--hdr-gutter)));
    margin-inline:auto;
    height:78px;
    display:flex;
    align-items:center;
    justify-content:space-between;
    gap:14px;
    position:relative;
  }}

  .header-glass::after{{
    content:"";
    position:absolute;
    left:22px; right:22px; bottom:0;
    height:2px;
    background: linear-gradient(90deg, transparent, rgba(79,70,229,.55), transparent);
    opacity:.9;
    pointer-events:none;
  }}

  .logo-container{{ display:inline-flex; align-items:center; line-height:0; text-decoration:none; }}
  .logo-img{{ height:38px; width:auto; object-fit:contain; filter: brightness(0) invert(1); opacity:.95; transition:.15s ease; }}
  .logo-container:hover .logo-img{{ opacity:1; transform: translateY(-1px); }}

  .nav-dock-container{{ display:flex; align-items:center; justify-content:center; flex:1 1 auto; min-width:0; }}
  .nav-dock{{
    background: rgba(255,255,255,0.62);
    border:1px solid rgba(15,23,42,0.07);
    padding:6px;
    border-radius:16px;
    display:flex;
    gap:6px;
    box-shadow:0 10px 30px -25px rgba(2,6,23,0.22);
    overflow-x:auto;
    scrollbar-width:none;
  }}
  .nav-dock::-webkit-scrollbar{{ display:none; }}

  .dock-btn{{
    width: var(--dock-btn-size);
    height: var(--dock-btn-size);
    flex: 0 0 var(--dock-btn-size);
    border-radius:12px;
    display:flex;
    align-items:center;
    justify-content:center;
    color:var(--muted);
    transition:.14s ease;
    border:1px solid transparent;
    text-decoration:none;
  }}
  .dock-btn i{{ font-size: var(--dock-icon-size); }}
  .dock-btn:hover{{ background: rgba(15,23,42,0.06); color: var(--ink-0); transform: translateY(-1px); }}
  .dock-btn.active{{ background: rgba(79,70,229,0.10); color: rgba(79,70,229,0.95); border-color: rgba(79,70,229,0.14); }}

  .admin-box{{
    display:flex; align-items:center; gap:12px;
    padding:6px 8px 6px 18px;
    background: rgba(255,255,255,0.64);
    border:1px solid rgba(15,23,42,0.07);
    border-radius:14px;
    height:50px;
    box-shadow:0 10px 25px -25px rgba(2,6,23,0.20);
  }}

  .logout-btn{{
    background-color:rgba(225,29,72,0.10);
    color:rgba(225,29,72,0.88);
    border:1px solid rgba(225,29,72,0.18);
    width: 36px; height:36px;
    border-radius: 12px;
    display:flex; align-items:center; justify-content:center;
    text-decoration:none;
  }}

  .text-user{{ color:var(--ink-0); font-weight:900; font-size:13px; }}
  .text-role{{ color:var(--muted); font-size:10px; letter-spacing:0.16em; font-family: ui-monospace, Menlo, Monaco, Consolas; }}

  /* Cards */
  .rn-card{{
    background: rgba(255,255,255,0.70);
    border: 1px solid rgba(15,23,42,0.08);
    border-radius: 18px;
    padding: 14px;
    box-shadow: 0 18px 50px -30px rgba(2, 6, 23, 0.28);
  }}
  .rn-title{{ font-weight: 900; color: var(--ink-0); font-size: 14px; margin-bottom: 4px; }}
  .rn-sub{{ color: var(--muted); font-size: 12px; }}

  /* Calendar */
  .cal-wrap{{ background: rgba(255,255,255,0.70); border:1px solid rgba(15,23,42,0.08); border-radius:18px; padding:14px;
    box-shadow: 0 18px 50px -30px rgba(2, 6, 23, 0.28); }}
  .cal-head{{ display:flex; align-items:end; justify-content:space-between; gap:12px; margin-bottom:10px; }}
  .cal-title{{ font-weight:900; color:var(--ink-0); font-size:14px; }}
  .cal-sub{{ font-size:12px; color:var(--muted); margin-top:4px; }}

  .cal-grid{{ display:grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap:10px; }}
  .cal-dow{{ font-size:11px; color: var(--muted); font-weight:800; text-align:center; padding: 6px 0 10px; }}

  .cal-cell{{ position:relative; height: 76px; border-radius: 16px;
    border: 1px solid rgba(15,23,42,0.08);
    background: rgba(255,255,255,0.55);
    box-shadow: 0 10px 25px -25px rgba(2,6,23,0.22);
    transition: .14s ease;
    overflow:hidden;
  }}
  .cal-cell:hover{{ transform: translateY(-1px); background: rgba(255,255,255,0.80); border-color: rgba(15,23,42,0.12); }}
  .cal-cell.today{{ border-color: rgba(79,70,229,0.35); box-shadow: 0 18px 40px -30px rgba(79,70,229,0.55); }}

  .cal-daynum{{ position:absolute; top:10px; right:12px; font-weight:900; color: var(--ink-0); font-size: 13px; }}
  .cal-badge{{ position:absolute; left:10px; top:10px; font-size:11px; font-weight:900; padding: 3px 8px;
    border-radius: 999px; border: 1px solid rgba(79,70,229,0.18);
    background: rgba(79,70,229,0.10); color: rgba(79,70,229,0.95);
  }}
  .cal-empty{{ border: 1px dashed rgba(15,23,42,0.10); background: rgba(255,255,255,0.30); box-shadow:none; }}

  .tip{{ position:absolute; inset:auto 10px 10px 10px; background: rgba(15,23,42,0.92);
    color: rgba(255,255,255,0.92); border-radius: 14px; padding: 10px;
    font-size: 11px; line-height: 1.7; opacity:0; transform: translateY(6px);
    pointer-events:none; transition: .12s ease;
  }}
  .cal-cell:hover .tip{{ opacity:1; transform: translateY(0px); }}
  .tip .trow{{ display:flex; align-items:center; justify-content:space-between; gap:8px; padding: 2px 0; }}
  .tip .pill{{ font-size:10px; padding: 2px 8px; border-radius:999px; border:1px solid rgba(255,255,255,0.14);
    background: rgba(255,255,255,0.08);
  }}

</style>
""", unsafe_allow_html=True)

    st.markdown('<div class="fluid-bg"></div>', unsafe_allow_html=True)

    nav = [
        ("dashboard", "fa-solid fa-grid-2", "داشبورد"),
        ("customers", "fa-solid fa-user-group", "مشتریان"),
        ("projects", "fa-solid fa-clipboard-list", "پروژه‌ها"),
        ("daily", "fa-solid fa-pen-to-square", "گزارش روزانه"),
        ("weekly", "fa-solid fa-calendar-week", "هفتگی"),
        ("monthly", "fa-solid fa-calendar-days", "ماهانه"),
    ]

    nav_links = ""
    for slug, icon, title in nav:
        cls = "dock-btn active" if slug == active_view else "dock-btn"
        nav_links += f"""
        <a target="_self" href="?view={slug}" class="{cls}" title="{title}">
          <i class="{icon}"></i>
        </a>
        """

    st.markdown(f"""
<div class="header-glass">
  <div class="header-inner">

    <a href="?view=dashboard" target="_self" class="logo-container" aria-label="Ramnoor Home">
      <img src="{logo_url}" alt="Ramnoor" class="logo-img">
    </a>

    <div class="nav-dock-container">
      <nav class="nav-dock">
        {nav_links}
      </nav>
    </div>

    <div class="admin-box">
      <a href="?view=dashboard" target="_self" class="logout-btn" title="خروج (دمو)">
        <i class="fa-solid fa-power-off" style="font-size:13px;"></i>
      </a>

      <div style="display:flex;flex-direction:column;align-items:flex-end; gap:2px;">
        <span class="text-user">{username}</span>
        <span class="text-role">{role.replace("_"," ")}</span>
      </div>
    </div>

  </div>
</div>
""", unsafe_allow_html=True)


# =========================
# Calendar Renderer
# =========================
def calendar_month_html(session, jy: int, jm: int):
    if not JDT_AVAILABLE:
        return "<div class='rn-card'>برای تقویم شمسی باید jdatetime نصب باشد.</div>"

    today_g = date.today()
    today_j = jdatetime.date.fromgregorian(date=today_g)

    j_first = jdatetime.date(jy, jm, 1)
    j_last = jdatetime.date(jy, jm, days_in_jmonth(jy, jm))
    g_first, g_last = j_first.togregorian(), j_last.togregorian()

    month_items = build_items(session, get_reports_in_range(session, g_first, g_last))
    by_g = {}
    for it in month_items:
        by_g.setdefault(it["date_g"], []).append(it)

    start_wd = j_first.weekday()  # Saturday=0..Friday=6
    dim = days_in_jmonth(jy, jm)

    cells = []
    for _ in range(start_wd):
        cells.append(("empty", None, None))
    for d in range(1, dim + 1):
        g = j2g(jy, jm, d)
        cells.append(("day", d, g))
    while len(cells) % 7 != 0:
        cells.append(("empty", None, None))

    title = f"{MONTH_NAMES[jm-1]} {jy}"
    html = f"""
<div class="cal-wrap">
  <div class="cal-head">
    <div>
      <div class="cal-title">📅 تقویم ماه جاری</div>
      <div class="cal-sub">{title}</div>
    </div>
    <div style="font-size:12px;color:var(--muted);font-weight:800;">
      پیگیری‌ها روی روزها Hover میشن
    </div>
  </div>

  <div class="cal-grid" style="margin-bottom:6px;">
"""
    for lab in WEEKDAY_LABELS:
        html += f"""<div class="cal-dow">{lab}</div>"""
    html += "</div><div class='cal-grid'>"

    for kind, d, g in cells:
        if kind == "empty":
            html += """<div class="cal-cell cal-empty"></div>"""
            continue

        tasks = by_g.get(g, [])
        badge = ""
        tip = ""
        if tasks:
            badge = f"""<div class="cal-badge">{len(tasks)} کار</div>"""
            lines = ""
            for t in tasks[:3]:
                pr = t["priority"]
                stt = t["status"]
                cust = (t["customer"] or "").strip()[:18]
                prod = (t["product"] or "").strip()[:18]
                left = (prod if prod else "پیگیری")
                lines += f"""
                <div class="trow">
                  <div style="max-width:160px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">
                    {cust} • {left}
                  </div>
                  <div class="pill">{pr} | {stt}</div>
                </div>
                """
            more = ""
            if len(tasks) > 3:
                more = f"<div style='opacity:.75;margin-top:6px;'>+ {len(tasks)-3} مورد دیگر…</div>"
            tip = f"""
            <div class="tip">
              <div style="font-weight:900;margin-bottom:6px;">کارهای این روز</div>
              {lines}
              {more}
            </div>
            """

        # today highlight
        cls_today = ""
        if (jy == today_j.year and jm == today_j.month and d == today_j.day):
            cls_today = " today"

        html += f"""
<div class="cal-cell{cls_today}">
  <div class="cal-daynum">{d}</div>
  {badge}
  {tip}
</div>
"""

    html += """
  </div>
</div>
"""
    return html


# =========================
# UI Cards
# =========================
def section_card(title: str, subtitle: str = ""):
    st.markdown(f"""
<div class="rn-card">
  <div class="rn-title">{title}</div>
  <div class="rn-sub">{subtitle}</div>
</div>
""", unsafe_allow_html=True)


# =========================
# Pages
# =========================
def dashboard_page():
    session = SessionLocal()
    show_flash()

    section_card("🏠 داشبورد", "تقویم + کارهای امروز / هفته / ماه")

    # Month controls
    if not JDT_AVAILABLE:
        st.warning("برای تقویم شمسی: pip install jdatetime")
        session.close()
        return

    jt = jdatetime.date.today()
    jy = int(qp_get("jy", jt.year))
    jm = int(qp_get("jm", jt.month))

    # prev/next month
    cA, cB, cC = st.columns([1, 3, 1])
    with cA:
        if st.button("◀ ماه قبل"):
            nm = jm - 1
            ny = jy
            if nm < 1:
                nm = 12
                ny -= 1
            qp_set(view="dashboard", jy=str(ny), jm=str(nm))
            st.rerun()

    with cC:
        if st.button("ماه بعد ▶"):
            nm = jm + 1
            ny = jy
            if nm > 12:
                nm = 1
                ny += 1
            qp_set(view="dashboard", jy=str(ny), jm=str(nm))
            st.rerun()

    # Calendar
    st.markdown(calendar_month_html(session, jy, jm), unsafe_allow_html=True)

    st.write("")
    today_g = date.today()
    w_start, w_end = week_range_saturday(today_g)

    today_items = build_items(session, get_reports_in_range(session, today_g, today_g))
    week_items = build_items(session, get_reports_in_range(session, w_start, w_end))

    c1, c2 = st.columns([1, 1])
    with c1:
        section_card("📌 کارهای امروز", "همون پیگیری‌های ثبت‌شده در گزارش روزانه")
        editable_reports_table(session, today_items, key_prefix="dash_today")

    with c2:
        section_card("📅 کارهای هفته", f"{g2j_str(w_start)} تا {g2j_str(w_end)}")
        editable_reports_table(session, week_items, key_prefix="dash_week")

    session.close()


def customers_page():
    session = SessionLocal()
    show_flash()

    section_card("👤 مشتریان", "ساخت مشتری + اشخاص + ملاقات‌ها + خریدها")

    left, right = st.columns([1, 1.2])

    # Create customer
    with left:
        st.markdown('<div class="rn-card"><div class="rn-title">➕ ایجاد مشتری</div><div class="rn-sub">اطلاعات پایه</div></div>', unsafe_allow_html=True)
        with st.form("create_customer", clear_on_submit=True):
            name = st.text_input("نام مشتری *")
            province = st.text_input("استان")
            city = st.text_input("شهر")
            phone = st.text_input("تلفن")
            submit = st.form_submit_button("✅ ثبت مشتری")

        if submit:
            if not name.strip():
                flash("error", "نام مشتری الزامی است.")
                st.rerun()
            else:
                session.add(Customer(
                    name=name.strip(),
                    province=province.strip(),
                    city=city.strip(),
                    phone=phone.strip()
                ))
                session.commit()
                flash("success", "✅ مشتری ثبت شد")
                st.rerun()

    # List customers
    with right:
        st.markdown('<div class="rn-card"><div class="rn-title">📋 لیست مشتریان</div><div class="rn-sub">سرچ و انتخاب</div></div>', unsafe_allow_html=True)
        q = st.text_input("🔎 سرچ مشتری", placeholder="نام / شهر / استان")
        rows = session.query(Customer).order_by(Customer.created_at.desc()).all()
        if q.strip():
            ql = q.strip().lower()
            rows = [r for r in rows if ql in (r.name or "").lower() or ql in (r.city or "").lower() or ql in (r.province or "").lower()]

        if rows:
            df = pd.DataFrame([{
                "ID": r.id,
                "نام مشتری": r.name,
                "استان": r.province or "",
                "شهر": r.city or "",
                "تلفن": r.phone or "",
            } for r in rows])
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.info("مشتری یافت نشد.")

    st.write("")
    customers = session.query(Customer).order_by(Customer.name.asc()).all()
    if not customers:
        session.close()
        return

    pick = st.selectbox("انتخاب مشتری:", [f"{c.name} (ID:{c.id})" for c in customers])
    cust_id = int(pick.split("ID:")[1].replace(")", "").strip())

    tab1, tab2, tab3 = st.tabs(["👥 اشخاص", "🤝 ملاقات‌ها", "🧾 خریدها"])

    # Contacts
    with tab1:
        st.markdown('<div class="rn-card"><div class="rn-title">اشخاص مشتری</div><div class="rn-sub">ثبت و نمایش لیست افراد مرتبط</div></div>', unsafe_allow_html=True)

        if hasattr(st, "dialog"):
            @st.dialog("افزودن شخص")
            def add_contact_dialog():
                with st.form("add_contact_dialog", clear_on_submit=True):
                    full_name = st.text_input("نام و نام خانوادگی *")
                    role = st.text_input("سمت")
                    phone = st.text_input("تلفن")
                    ok = st.form_submit_button("✅ ثبت")
                if ok:
                    if not full_name.strip():
                        flash("error", "نام شخص الزامی است.")
                        st.rerun()
                    session.add(Contact(customer_id=cust_id, full_name=full_name.strip(), role=role.strip(), phone=phone.strip()))
                    session.commit()
                    flash("success", "✅ شخص ثبت شد")
                    st.rerun()

            if st.button("➕ افزودن شخص"):
                add_contact_dialog()
        else:
            with st.expander("➕ افزودن شخص", expanded=True):
                with st.form("add_contact", clear_on_submit=True):
                    full_name = st.text_input("نام و نام خانوادگی *")
                    role = st.text_input("سمت")
                    phone = st.text_input("تلفن")
                    ok = st.form_submit_button("✅ افزودن")
                if ok:
                    if not full_name.strip():
                        flash("error", "نام شخص الزامی است.")
                        st.rerun()
                    session.add(Contact(customer_id=cust_id, full_name=full_name.strip(), role=role.strip(), phone=phone.strip()))
                    session.commit()
                    flash("success", "✅ شخص ثبت شد")
                    st.rerun()

        contacts = session.query(Contact).filter(Contact.customer_id == cust_id).order_by(Contact.full_name.asc()).all()
        if contacts:
            cdf = pd.DataFrame([{"نام": x.full_name, "سمت": x.role or "", "تلفن": x.phone or ""} for x in contacts])
            st.dataframe(cdf, use_container_width=True, hide_index=True)
        else:
            st.info("شخصی ثبت نشده.")

    # Meetings
    with tab2:
        st.markdown('<div class="rn-card"><div class="rn-title">ملاقات‌ها</div><div class="rn-sub">ثبت تاریخ ملاقات و توضیحات</div></div>', unsafe_allow_html=True)

        with st.form("add_meeting", clear_on_submit=True):
            meet_date = jalali_dropdown_picker("meet", date.today())
            note = st.text_area("توضیح کوتاه")
            ok = st.form_submit_button("✅ ثبت ملاقات")

        if ok:
            session.add(Meeting(customer_id=cust_id, meet_date=meet_date, note=note.strip()))
            session.commit()
            flash("success", "✅ ملاقات ثبت شد")
            st.rerun()

        meetings = session.query(Meeting).filter(Meeting.customer_id == cust_id).order_by(Meeting.meet_date.desc()).all()
        if meetings:
            mdf = pd.DataFrame([{"تاریخ": g2j_str(x.meet_date), "توضیح": (x.note or "")[:220]} for x in meetings])
            st.dataframe(mdf, use_container_width=True, hide_index=True)
        else:
            st.info("ملاقاتی ثبت نشده.")

    # Purchases
    with tab3:
        st.markdown('<div class="rn-card"><div class="rn-title">خریدها</div><div class="rn-sub">ثبت مبلغ خرید و توضیح</div></div>', unsafe_allow_html=True)

        with st.form("add_purchase", clear_on_submit=True):
            purchase_date = jalali_dropdown_picker("pur", date.today())
            amount = st.number_input("مبلغ", min_value=0.0, value=0.0, step=100000.0)
            note = st.text_area("شرح خرید")
            ok = st.form_submit_button("✅ ثبت خرید")

        if ok:
            session.add(Purchase(customer_id=cust_id, purchase_date=purchase_date, amount=float(amount), note=note.strip()))
            session.commit()
            flash("success", "✅ خرید ثبت شد")
            st.rerun()

        purchases = session.query(Purchase).filter(Purchase.customer_id == cust_id).order_by(Purchase.purchase_date.desc()).all()
        if purchases:
            pdf = pd.DataFrame([{"تاریخ": g2j_str(x.purchase_date), "مبلغ": x.amount if x.amount else "", "توضیح": (x.note or "")[:220]} for x in purchases])
            st.dataframe(pdf, use_container_width=True, hide_index=True)
        else:
            st.info("خریدی ثبت نشده.")

    session.close()


def projects_page():
    session = SessionLocal()
    show_flash()

    section_card("🏗️ پروژه‌ها", "پروژه یک سطح بالاتر از مشتری است")

    customers = session.query(Customer).order_by(Customer.name.asc()).all()
    if not customers:
        flash("error", "اول مشتری بساز.")
        st.rerun()

    with st.expander("➕ ایجاد پروژه", expanded=True):
        pick = st.selectbox("انتخاب مشتری:", [f"{c.name} (ID:{c.id})" for c in customers])
        cust_id = int(pick.split("ID:")[1].replace(")", "").strip())

        with st.form("create_project", clear_on_submit=True):
            name = st.text_input("نام پروژه *")
            address = st.text_area("آدرس")
            area = st.number_input("مساحت", min_value=0.0, value=0.0, step=10.0)
            volume = st.number_input("حجم (اختیاری)", min_value=0.0, value=0.0, step=10.0)
            est = st.number_input("برآورد تعداد", min_value=0.0, value=0.0, step=1.0)
            ok = st.form_submit_button("✅ ثبت پروژه")

        if ok:
            if not name.strip():
                flash("error", "نام پروژه الزامی است.")
                st.rerun()

            session.add(Project(
                customer_id=cust_id,
                name=name.strip(),
                address=address.strip(),
                area=float(area) if area > 0 else None,
                volume=float(volume) if volume > 0 else None,
                estimated_qty=float(est) if est > 0 else None
            ))
            session.commit()
            flash("success", "✅ پروژه ثبت شد")
            st.rerun()

    rows = session.query(Project).order_by(Project.created_at.desc()).all()
    if rows:
        cust_map = {c.id: c.name for c in customers}
        df = pd.DataFrame([{
            "ID": p.id,
            "پروژه": p.name,
            "مشتری": cust_map.get(p.customer_id, ""),
            "مساحت": p.area if p.area is not None else "",
            "حجم": p.volume if p.volume is not None else "",
            "برآورد تعداد": p.estimated_qty if p.estimated_qty is not None else "",
        } for p in rows])
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("پروژه‌ای ثبت نشده.")

    session.close()


def daily_report_page():
    session = SessionLocal()
    show_flash()

    section_card("📝 گزارش روزانه", "تعریف کار فقط از همین صفحه انجام می‌شود")

    customers = session.query(Customer).order_by(Customer.name.asc()).all()
    if not customers:
        flash("error", "اول مشتری بساز.")
        st.rerun()

    pick = st.selectbox("مشتری:", [f"{c.name} (ID:{c.id})" for c in customers])
    cust_id = int(pick.split("ID:")[1].replace(")", "").strip())

    projects = session.query(Project).filter(Project.customer_id == cust_id).order_by(Project.name.asc()).all()
    contacts = session.query(Contact).filter(Contact.customer_id == cust_id).order_by(Contact.full_name.asc()).all()

    proj_id = None
    if projects:
        p_pick = st.selectbox("پروژه:", ["(بدون پروژه)"] + [f"{p.name} (ID:{p.id})" for p in projects])
        if p_pick != "(بدون پروژه)":
            proj_id = int(p_pick.split("ID:")[1].replace(")", "").strip())

    cont_id = None
    if contacts:
        c_pick = st.selectbox("شخص:", ["(بدون شخص)"] + [f"{c.full_name} (ID:{c.id})" for c in contacts])
        if c_pick != "(بدون شخص)":
            cont_id = int(c_pick.split("ID:")[1].replace(")", "").strip())

    st.write("")
    st.markdown('<div class="rn-card"><div class="rn-title">ثبت پیگیری</div><div class="rn-sub">با تاریخ پیگیری در تقویم نمایش داده می‌شود</div></div>', unsafe_allow_html=True)

    with st.form("create_report", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            product = st.text_input("محصول مورد مذاکره")
            followup = jalali_dropdown_picker("follow", date.today())
        with c2:
            status = st.selectbox("وضعیت", STATUS_OPTIONS, index=0)
            priority = st.selectbox("اولویت", PRIORITY_OPTIONS, index=0)

        result = st.text_area("نتیجه / توضیحات")
        ok = st.form_submit_button("✅ ذخیره گزارش")

    if ok:
        session.add(DailyReport(
            customer_id=cust_id,
            project_id=proj_id,
            contact_id=cont_id,
            product=product.strip(),
            result=result.strip(),
            followup_date=followup,
            status=status,
            priority=priority
        ))
        session.commit()
        flash("success", "✅ گزارش روزانه ثبت شد")
        st.rerun()

    st.write("")
    st.markdown('<div class="rn-card"><div class="rn-title">📌 گزارش‌های اخیر</div><div class="rn-sub">ویرایش سریع وضعیت/اولویت هم همینجا</div></div>', unsafe_allow_html=True)

    q = st.text_input("🔎 سرچ", placeholder="مشتری/پروژه/محصول/نتیجه")
    st_filter = st.selectbox("فیلتر وضعیت", ["همه"] + STATUS_OPTIONS, index=0)
    pr_filter = st.selectbox("فیلتر اولویت", ["همه"] + PRIORITY_OPTIONS, index=0)

    rows = session.query(DailyReport).order_by(DailyReport.created_at.desc()).limit(200).all()
    items = filter_items(build_items(session, rows), q, st_filter, pr_filter)
    editable_reports_table(session, items, key_prefix="all_reports")

    session.close()


def weekly_page():
    session = SessionLocal()
    show_flash()

    section_card("📅 برنامه هفتگی", "فقط نمایش و مدیریت؛ تعریف کار از گزارش روزانه")

    start, end = week_range_saturday(date.today())
    rows = get_reports_in_range(session, start, end)
    items = build_items(session, rows)

    editable_reports_table(session, items, key_prefix="weekly")
    session.close()


def monthly_page():
    session = SessionLocal()
    show_flash()

    section_card("🗓️ برنامه ماهانه", "نمایش پیگیری‌های ماه جاری")

    if not JDT_AVAILABLE:
        st.error("برای شمسی باید jdatetime نصب باشد: pip install jdatetime")
        session.close()
        return

    jt = jdatetime.date.today()
    jy, jm = jt.year, jt.month

    j_first = jdatetime.date(jy, jm, 1)
    j_last = jdatetime.date(jy, jm, days_in_jmonth(jy, jm))
    g_first, g_last = j_first.togregorian(), j_last.togregorian()

    rows = get_reports_in_range(session, g_first, g_last)
    items = build_items(session, rows)

    editable_reports_table(session, items, key_prefix="monthly")
    session.close()


# =========================
# Router
# =========================
VIEW = qp_get("view", "dashboard")

inject_base_style(
    bg_path="static/img/bck.jpg",
    logo_url="https://www.ramnoor.com/Portals/0/logo.png",
    username=st.session_state.get("rn_username", "Omid"),
    role=st.session_state.get("rn_role", "sales_support"),
    active_view=VIEW
)

if VIEW == "dashboard":
    dashboard_page()
elif VIEW == "customers":
    customers_page()
elif VIEW == "projects":
    projects_page()
elif VIEW == "daily":
    daily_report_page()
elif VIEW == "weekly":
    weekly_page()
elif VIEW == "monthly":
    monthly_page()
else:
    qp_set(view="dashboard")
    st.rerun()
