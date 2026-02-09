# core/security.py
from functools import wraps
from flask import abort
from flask_login import current_user

def roles_required(*roles: str):
    roles = set(roles)

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                abort(401)
            if not getattr(current_user, "is_active", True):
                abort(403)
            if getattr(current_user, "role", None) not in roles:
                abort(403)
            return fn(*args, **kwargs)
        return wrapper
    return decorator
