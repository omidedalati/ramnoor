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
    
    # Login with Flask-Login
    with c:
        with app.test_request_context():
            login_user(test_user)
        
        # Make request within same session
        resp = c.get('/user/custom/sheet?archive_id=1')
        print(f'Response status: {resp.status_code}')
        if resp.status_code == 302:
            print(f'Redirect to: {resp.headers.get("Location")}')
        else:
            data = resp.data.decode('utf-8')
            if '24003001' in data:
                print('✓ BOM data found!')
            if 'const archivedData' in data:
                print('✓ archivedData found!')

