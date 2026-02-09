# app_admin/__init__.py
# -*- coding: utf-8 -*-
from flask import Blueprint

app_admin_bp = Blueprint(
    "app_admin",
    __name__,
    template_folder="../templates",   # ✅ مهم
)

from . import routes  # noqa
