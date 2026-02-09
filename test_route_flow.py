from app import app
from core.models import User, db
from flask_login import login_user
import json

with app.app_context():
    # Create test user
    test_user = User.query.filter_by(username='test').first()
    if not test_user:
        test_user = User(username='test')
        test_user.set_password('test')
        db.session.add(test_user)
        db.session.commit()
    
    # Make direct request to customize endpoint
    c = app.test_client()
    
    # First check if customize route works
    with c.session_transaction() as sess:
        sess['user'] = test_user.id
    
    resp = c.get('/archive/customize/1', follow_redirects=False)
    location = resp.headers.get('Location')
    print(f"Customize route redirect location: {location}")
    
    if location:
        # Extract the final URL
        print(f"\nWould navigate to: {location}")
        
        # Try to extract what URL params would be
        if '?archive_id' in location:
            print("✓ archive_id param is being passed")
        if '/user/custom/' in location:
            print("✓ Redirecting to custom_product route")
