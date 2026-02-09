import sys
if 'app' in sys.modules: del sys.modules['app']
from app import app
from core.models import User, db
from flask_login import login_user

with app.app_context():
    test_user = User.query.filter_by(username='test').first()
    if not test_user:
        test_user = User(username='test')
        test_user.set_password('test')
        db.session.add(test_user)
        db.session.commit()
    
    c = app.test_client()
    
    with app.test_request_context():
        login_user(test_user)
        resp = c.get('/archive/group/sheet')
        if resp.status_code == 200:
            data = resp.data.decode('utf-8')
            if '/archive/item/1' in data:
                print('✓ archive_group links point to /archive/item/')
            if '/archive/customize' in data:
                print('✗ archive_group still has old customize links')
        else:
            print(f'Archive group not accessible: {resp.status_code}')
