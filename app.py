# app.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import os
from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_login import LoginManager, login_user, logout_user, current_user

from core.db import db
from core.models import User

# Blueprints
from admin import admin_bp
from admin.archive_routes import admin_archive_bp
from user import user_bp
from user.archive_routes import archive_bp
from control import control_bp
from app_admin import app_admin_bp
from supervisor import supervisor_bp


def create_app() -> Flask:
    app = Flask(__name__)

    # ✅ امنیت: SECRET_KEY از env (روی سرور باید ست بشه)
    app.secret_key = os.environ.get("SECRET_KEY", "CHANGE_ME_IN_PRODUCTION")

    # ✅ کوکی‌های امن‌تر
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # اگر https داری True کن
        SESSION_COOKIE_SECURE=(os.environ.get("SESSION_COOKIE_SECURE", "0").strip() in ("1", "true", "True")),
    )

    # ✅ DB (SQLite) - قابل override با env
    app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "sqlite:///app.db")
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    db.init_app(app)

    # ✅ Login manager
    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = "login"

    @login_manager.user_loader
    def load_user(user_id: str):
        try:
            return db.session.get(User, int(user_id))
        except Exception:
            return None

    # ✅ ساخت جدول‌ها + ساخت اولین app_admin اگر DB خالی بود
    def bootstrap_default_users():
        try:
            if User.query.count() == 0:
                u = User(username="appadmin", role="app_admin", is_active=True)
                u.set_password("app123")  # بعداً عوضش کن
                db.session.add(u)
                db.session.commit()
        except Exception:
            db.session.rollback()
            raise

    with app.app_context():
        db.create_all()
        # Apply lightweight SQLite migrations for existing DBs (no Alembic).
        try:
            from migrate_schema import run_migration
            run_migration()
        except Exception:
            # Migration is best-effort; app can still run on fresh DBs.
            pass
        bootstrap_default_users()

    # ✅ ثبت بلوپرینت‌ها
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(admin_archive_bp, url_prefix="/admin/archive")
    app.register_blueprint(user_bp, url_prefix="/user")
    app.register_blueprint(archive_bp, url_prefix="/archive")
    app.register_blueprint(control_bp, url_prefix="/control")
    app.register_blueprint(app_admin_bp, url_prefix="/app_admin")
    app.register_blueprint(supervisor_bp, url_prefix="/supervisor")

    # Register template filters
    from core.common import to_jalali_str
    app.add_template_filter(to_jalali_str, name='to_jalali')

    # =========================
    # Auth Routes
    # =========================
    @app.route("/", methods=["GET", "POST"])
    def login():
        if current_user.is_authenticated:
            # هدایت بر اساس رول
            role = getattr(current_user, "role", "") or ""
            if role == "admin":
                return redirect(url_for("admin.admin_panel"))
            if role == "user":
                return redirect(url_for("user.dashboard"))
            if role == "project_control":
                return redirect(url_for("control.home"))
            if role == "app_admin":
                return redirect(url_for("app_admin.dashboard"))
            if role == "supervisor":
                return redirect(url_for("supervisor.dashboard"))

        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            password = (request.form.get("password") or "").strip()

            user = User.query.filter_by(username=username).first()
            if user and user.is_active and user.check_password(password):
                login_user(user)

                # برای UI فعلی که با session کار می‌کنه
                session["user"] = user.username
                session["role"] = user.role

                if user.role == "admin":
                    return redirect(url_for("admin.admin_panel"))
                elif user.role == "user":
                    return redirect(url_for("user.dashboard"))
                elif user.role == "project_control":
                    return redirect(url_for("control.home"))
                elif user.role == "app_admin":
                    return redirect(url_for("app_admin.dashboard"))
                elif user.role == "supervisor":
                    return redirect(url_for("supervisor.dashboard"))
                else:
                    logout_user()
                    session.clear()
                    flash("نقش کاربر معتبر نیست.", "danger")
            else:
                flash("نام کاربری یا رمز عبور اشتباه است.", "danger")

        return render_template("login.html")

    @app.route("/logout")
    def logout():
        logout_user()
        session.clear()
        return redirect(url_for("login"))

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    debug = os.environ.get("FLASK_DEBUG", "0").strip() in ("1", "true", "True")
    app.run(debug=debug, host="0.0.0.0", port=port)
