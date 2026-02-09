# core/supervisor/supervisor_service.py
# -*- coding: utf-8 -*-
"""
خدمات سوپروایزر
نظارت و گزارش‌گیری
"""

from typing import List, Dict, Any, Optional
from datetime import datetime
from core.db import db
from core.models import User
from core.common import now_utc_plus_0330


def get_all_users() -> List[Dict[str, Any]]:
    """دریافت تمام کاربران برای نظارت"""
    try:
        users = User.query.all()
        return [
            {
                "id": u.id,
                "username": u.username,
                "role": u.role,
                "is_active": u.is_active,
                "created_at": u.created_at.isoformat() if u.created_at else None,
            }
            for u in users
        ]
    except Exception as e:
        print(f"Error fetching users: {e}")
        return []


def get_user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    """دریافت اطلاعات کاربر"""
    try:
        u = db.session.get(User, user_id)
        if not u:
            return None

        return {
            "id": u.id,
            "username": u.username,
            "role": u.role,
            "is_active": u.is_active,
            "created_at": u.created_at.isoformat() if u.created_at else None,
        }
    except Exception as e:
        print(f"Error fetching user: {e}")
        return None


def update_user_status(user_id: int, is_active: bool) -> bool:
    """فعال/غیرفعال کردن کاربر"""
    try:
        u = db.session.get(User, user_id)
        if not u:
            return False

        u.is_active = is_active
        db.session.commit()
        return True
    except Exception as e:
        print(f"Error updating user status: {e}")
        db.session.rollback()
        return False


def get_dashboard_summary() -> Dict[str, Any]:
    """خلاصه‌ای از داشبورد"""
    try:
        total_users = User.query.count()
        active_users = User.query.filter_by(is_active=True).count()
        admins = User.query.filter_by(role="admin").count()
        supervisors = User.query.filter_by(role="supervisor").count()
        users = User.query.filter_by(role="user").count()

        return {
            "total_users": total_users,
            "active_users": active_users,
            "admin_count": admins,
            "supervisor_count": supervisors,
            "user_count": users,
            "timestamp": now_utc_plus_0330().isoformat(),
        }
    except Exception as e:
        print(f"Error getting dashboard summary: {e}")
        return {}
