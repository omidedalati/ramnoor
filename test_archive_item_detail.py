import sys
if 'app' in sys.modules:
    del sys.modules['app']

from app import app
from core.models import User, db
from flask_login import login_user

with app.app_context():
    # Create test user
    test_user = User.query.filter_by(username='test').first()
    if not test_user:
        test_user = User(username='test')
        test_user.set_password('test')
        db.session.add(test_user)
        db.session.commit()
    
    c = app.test_client()
    
    # Test archive_item_detail route using test_request_context for proper login
    with app.test_request_context():
        login_user(test_user)
        
        # Make request
        resp = c.get('/archive/item/1')
        print(f'Status: {resp.status_code}')
    
    if resp.status_code == 200:
        data = resp.data.decode('utf-8')
        checks = [
            ('تست ورق' in data, 'Product name found'),
            ('TEST-001' in data, 'Product code found'),
            ('24003001' in data, 'BOM item found'),
            ('بروزرسانی قیمت' in data, 'Refresh button found'),
            ('ویرایش' in data, 'Edit button found'),
            ('editModal' in data, 'Edit modal found'),
        ]
        for check, label in checks:
            print(f"  {'✓' if check else '✗'} {label}")
    else:
        print(f"Failed to load page")
        print(f"Redirect: {resp.headers.get('Location')}")
