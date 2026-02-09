#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Validation script - پروژه را بررسی کنید
"""

import os
from pathlib import Path

def check_files():
    """بررسی وجود تمام فایل‌های لازم"""
    project_root = Path(__file__).parent
    
    required_files = [
        # Models and services
        "core/models.py",
        "core/archive_service.py",
        "core/ready_product_service.py",
        "user/__init__.py",
        "user/archive_routes.py",
        "app.py",
        
        # Templates
        "templates/user/custom_product.html",
        "templates/user/archive_group.html",
        "templates/user/archive_item_detail.html",
        "templates/user/archive_subcat.html",
        "templates/user/my_drafts.html",
        "templates/user/edit_draft.html",
        
        # Migration
        "migrate_schema.py",
    ]
    
    missing = []
    for file_path in required_files:
        full_path = project_root / file_path
        if not full_path.exists():
            missing.append(file_path)
        else:
            print(f"✅ {file_path}")
    
    if missing:
        print(f"\n❌ فایل‌های گمشده:")
        for f in missing:
            print(f"   - {f}")
        return False
    
    print(f"\n✅ تمام {len(required_files)} فایل موجود است")
    return True


def check_imports():
    """بررسی import‌های مهم"""
    checks = [
        ("Archive service imports", "from core.archive_service import"),
        ("Archive routes", "from user.archive_routes import archive_bp"),
        ("Custom product routes", "from user import user_bp"),
    ]
    
    app_path = Path(__file__).parent / "app.py"
    content = app_path.read_text(encoding='utf-8')
    
    all_ok = True
    for check_name, import_str in checks:
        if import_str in content:
            print(f"✅ {check_name}")
        else:
            print(f"❌ {check_name} - گمشده")
            all_ok = False
    
    return all_ok


def main():
    print("=" * 50)
    print("🔍 بررسی پروژه")
    print("=" * 50)
    
    print("\n📁 بررسی فایل‌ها:")
    files_ok = check_files()
    
    print("\n📦 بررسی Import‌ها:")
    imports_ok = check_imports()
    
    print("\n" + "=" * 50)
    if files_ok and imports_ok:
        print("✅ پروژه آماده برای تست است!")
    else:
        print("⚠️  برخی مشکلات وجود دارد")
    print("=" * 50)


if __name__ == "__main__":
    main()
