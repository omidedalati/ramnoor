from app import app
from core.models import User, db
from core.archive_service import get_archive_item, archive_product
from user import __init__ as user_init
import json

with app.app_context():
    # Get the archive item
    item = get_archive_item(1)
    if item is None:
        item = archive_product(
            product_id=None,
            product_code="TEST_PAYLOAD_001",
            product_name="محصول تست",
            product_desc="محصول تستی برای payload",
            group_slug="test_group",
            subcategory_slug="test_subcat",
            primary_image_data=None,
            primary_image_filename="",
            primary_image_mime="image/jpeg",
            bom_json=[{"line_key": "line_1", "item_name": "آیتم تست", "line_kind": "manual", "qty": 1, "unit_price": 100}],
            final_price=100.0,
            total_weight_kg=1.0,
        )
    print(f'Archive item: {item.product_name}')
    print(f'Archive BOM type: {type(item.bom_json)}')
    print(f'Archive BOM: {item.bom_json}')
    
    # Simulate what custom_product route does
    archive_payload = {
        "id": item.id,
        "product_name": item.product_name,
        "product_desc": item.product_desc,
        "product_code": item.product_code,
        "bom_json": item.bom_json or [],
        "primary_image_base64": None,
        "primary_image_mime": item.primary_image_mime,
        "primary_image_filename": item.primary_image_filename,
        "group_slug": item.group_slug,
        "subcategory_slug": item.subcategory_slug,
    }
    
    print(f'\narchived_product payload:')
    print(json.dumps(archive_payload, indent=2, default=str))
    
    # Check what template should see
    from jinja2 import Environment
    env = Environment()
    template_str = "{{ archived_product|tojson }}"
    tmpl = env.from_string(template_str)
    result = tmpl.render(archived_product=archive_payload)
    print(f'\nTemplate render result:')
    print(result[:200])
