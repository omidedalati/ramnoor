import sys
# Clear the module cache
if 'app' in sys.modules:
    del sys.modules['app']
if 'user.archive_routes' in sys.modules:
    del sys.modules['user.archive_routes']

from app import app

with app.app_context():
    # Check all routes
    rules = [str(rule) for rule in app.url_map.iter_rules()]
    
    item_routes = [r for r in rules if '/item/' in r]
    print(f"Found {len(item_routes)} '/item/' routes:")
    for rule in sorted(item_routes):
        print(f"  {rule}")
    
    customize_routes = [r for r in rules if 'customize' in r]
    print(f"\nFound {len(customize_routes)} customize routes:")
    for rule in sorted(customize_routes):
        print(f"  {rule}")
