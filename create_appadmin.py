#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Create appadmin user
"""
from app import create_app
from core.db import db
from core.models import User

app = create_app()
with app.app_context():
    # Check if appadmin already exists
    existing = User.query.filter_by(username='appadmin').first()
    if existing:
        # Update password if exists
        existing.set_password('appadmin123')
        existing.role = 'appadmin'
        existing.is_active = True
        db.session.commit()
        print('✅ کاربر appadmin بروز شد')
    else:
        # Create new appadmin user
        appadmin = User(username='appadmin', role='appadmin', is_active=True)
        appadmin.set_password('appadmin123')
        db.session.add(appadmin)
        db.session.commit()
        print('✅ کاربر appadmin ایجاد شد')
    
    user = User.query.filter_by(username='appadmin').first()
    print(f'   Username: {user.username}')
    print(f'   Password: appadmin123')
    print(f'   Role: {user.role}')
    print(f'   ID: {user.id}')
    print(f'   Active: {user.is_active}')
