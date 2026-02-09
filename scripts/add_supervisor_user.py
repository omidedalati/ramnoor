#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
اسکریپت برای اضافه کردن کاربر supervisor
استفاده: python scripts/add_supervisor_user.py
"""

import sys
import os

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app, db
from core.models import User


def main():
    app = create_app()

    with app.app_context():
        # بررسی وجود کاربر
        existing = User.query.filter_by(username="khodabakhshian").first()
        if existing:
            print("⚠️  کاربر khodabakhshian از قبل وجود دارد!")
            response = input("آیا می‌خواهید آن را حذف و دوباره ایجاد کنید؟ (y/n): ").strip().lower()
            if response == "y":
                db.session.delete(existing)
                db.session.commit()
                print("✅ کاربر قدیم حذف شد")
            else:
                print("❌ عملیات لغو شد")
                return

        # ساخت کاربر جدید
        supervisor_user = User(
            username="khodabakhshian",
            role="supervisor",
            is_active=True,
        )
        supervisor_user.set_password("123456")

        try:
            db.session.add(supervisor_user)
            db.session.commit()
            print("✅ کاربر supervisor با موفقیت ایجاد شد!")
            print("───────────────────────────────────────")
            print(f"نام کاربری: khodabakhshian")
            print(f"رمز عبور: 123456")
            print(f"نقش: supervisor")
            print(f"وضعیت: فعال")
            print("───────────────────────────────────────")
            print("✨ این کاربر اکنون می‌تواند در داشبورد supervisor وارد شود")
        except Exception as e:
            db.session.rollback()
            print(f"❌ خطا در ایجاد کاربر: {e}")
            sys.exit(1)


if __name__ == "__main__":
    main()
