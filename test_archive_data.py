from app import app
from core.archive_service import get_archive_item

with app.app_context():
    item = get_archive_item(1)
    if item:
        print('Archive item 1 found')
        print(f'group_slug: {item.group_slug}')
        print(f'subcategory_slug: {item.subcategory_slug}')
        print(f'product_name: {item.product_name}')
    else:
        print('No archive items')
