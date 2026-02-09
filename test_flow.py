from app import app
from core.models import User, db

with app.app_context():
    # Create test client
    c = app.test_client()
    
    # Create a test user or get existing one
    test_user = User.query.filter_by(username='test').first()
    if not test_user:
        test_user = User(username='test')
        test_user.set_password('test')
        db.session.add(test_user)
        db.session.commit()
    
    # Login using request context
    with c:
        with c.session_transaction() as sess:
            # Set user in session (checked by _is_logged_in())
            sess['user'] = test_user.id
        
        # Go directly to custom_product with archive_id
        resp = c.get('/user/custom/sheet?archive_id=1')
        print(f'Status: {resp.status_code}')
        
        # Check response
        data = resp.data.decode('utf-8')
        
        if 'const archivedData' in data:
            print('✓ archivedData assignment found in JavaScript')
        elif 'archived_product' in data:
            print('✓ archived_product variable found')
        else:
            print('✗ Neither archivedData nor archived_product found')
        
        if '24003001' in data:
            print('✓ BOM item 24003001 found in response')
        else:
            print('✗ BOM item NOT found')
        
        # Show whether archive_id parameter is in the URL
        if 'archive_id=1' in data or 'archivedIdHidden' in data:
            print('✓ archive_id parameter is present')
