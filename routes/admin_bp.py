# user_bp.py
import os
import pandas as pd
from datetime import datetime
from flask import Blueprint, render_template, session, redirect, url_for, request

user_bp = Blueprint("user_bp", __name__)

# مسیرهای داده و تصویر
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
PRODUCT_DIR = os.path.join(BASE_DIR, "data", "product")
IMAGE_DIR = os.path.join(BASE_DIR, "static", "img")

def _list_products():
    """خواندن فایل‌های اکسل از data/product و ساخت لیست محصولات با تصویر هم‌نام."""
    products = []
    if not os.path.isdir(PRODUCT_DIR):
        return products

    for file in os.listdir(PRODUCT_DIR):
        if file.lower().endswith(".xlsx"):
            name = os.path.splitext(file)[0]
            # جستجوی تصویر هم‌نام
            image_path = None
            for ext in [".jpg", ".png", ".jpeg", ".webp"]:
                img_file = os.path.join(IMAGE_DIR, f"{name}{ext}")
                if os.path.exists(img_file):
                    image_path = f"/static/img/{name}{ext}"
                    break
            if not image_path:
                image_path = "https://placehold.co/400x300/334155/e2e8f0?text=No+Image"

            products.append({"id": name, "name": name, "image": image_path})
    return products


# ------------------------------
# 🏠 داشبورد کاربر
# ------------------------------
@user_bp.route("/user/dashboard")
def user_dashboard():
    if "user" not in session or session.get("role") != "user":
        return redirect(url_for("login"))
    products = _list_products()
    return render_template("user/dashboard.html", products=products)


# ------------------------------
# 🔍 جزئیات محصول
# ------------------------------
@user_bp.route("/user/product/<product_name>", methods=["GET", "POST"])
def user_product_detail(product_name):
    if "user" not in session or session.get("role") != "user":
        return redirect(url_for("login"))

    excel_file = os.path.join(PRODUCT_DIR, f"{product_name}.xlsx")
    if not os.path.exists(excel_file):
        return "⚠️ فایل محصول یافت نشد", 404

    try:
        df = pd.read_excel(excel_file)
    except Exception as e:
        return f"⚠️ خطا در خواندن فایل: {e}", 500

    # تصویر محصول
    image_path = None
    for ext in [".jpg", ".png", ".jpeg", ".webp"]:
        img_file = os.path.join(IMAGE_DIR, f"{product_name}{ext}")
        if os.path.exists(img_file):
            image_path = f"/static/img/{product_name}{ext}"
            break
    if not image_path:
        image_path = "https://placehold.co/400x300/334155/e2e8f0?text=No+Image"

    parameters = df.to_dict(orient="records")

    # افزودن به سبد خرید
    if request.method == "POST":
        quantity = int(request.form.get("quantity", 1))
        unit_price = float(df["قیمت"].mean()) if "قیمت" in df.columns else 1000
        total_price = round(unit_price * quantity, 2)

        cart_item = {
            "id": product_name,
            "name": product_name,
            "quantity": quantity,
            "unit_price": unit_price,
            "total_price": total_price,
        }

        session.setdefault("cart", []).append(cart_item)
        session.modified = True
        return redirect(url_for("user_bp.user_cart"))

    return render_template(
        "user/detail.html",
        product_name=product_name,
        image=image_path,
        parameters=parameters
    )


# ------------------------------
# 🧺 سبد خرید
# ------------------------------
@user_bp.route("/user/cart", methods=["GET", "POST"])
def user_cart():
    if "user" not in session or session.get("role") != "user":
        return redirect(url_for("login"))
    cart = session.get("cart", [])
    total = sum(item["total_price"] for item in cart)
    return render_template("user/cart.html", cart=cart, total=total)


# ------------------------------
# ❌ حذف آیتم از سبد
# ------------------------------
@user_bp.route("/user/cart/remove/<product_id>", methods=["POST"])
def user_cart_remove(product_id):
    cart = session.get("cart", [])
    session["cart"] = [item for item in cart if item["id"] != product_id]
    session.modified = True
    return redirect(url_for("user_bp.user_cart"))


# ------------------------------
# 🧾 فاکتور نهایی
# ------------------------------
@user_bp.route("/user/invoice")
def user_invoice():
    if "user" not in session or session.get("role") != "user":
        return redirect(url_for("login"))

    cart = session.get("cart", [])
    subtotal = sum(item["total_price"] for item in cart)
    tax = round(subtotal * 0.09, 2)
    total = round(subtotal + tax, 2)
    date = datetime.now().strftime("%Y-%m-%d %H:%M")

    return render_template(
        "user/invoice.html",
        cart=cart,
        subtotal=subtotal,
        tax=tax,
        total=total,
        date=date
    )
