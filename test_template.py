from app import app
from core.models import User, db
from core.archive_service import get_archive_item, archive_product
import base64

with app.app_context():
    # Get the archive item
    item = get_archive_item(1)
    if item is None:
        item = archive_product(
            product_id=None,
            product_code="TEST_TEMPLATE_001",
            product_name="محصول تست",
            product_desc="محصول تستی برای template",
            group_slug="test_group",
            subcategory_slug="test_subcat",
            primary_image_data=None,
            primary_image_filename="",
            primary_image_mime="image/jpeg",
            bom_json=[{"line_key": "line_1", "item_name": "آیتم تست", "line_kind": "manual", "qty": 1, "unit_price": 100}],
            final_price=100.0,
            total_weight_kg=1.0,
        )
    
    # Create archived_product payload like the route does
    archive_payload = {
        "id": item.id,
        "product_name": item.product_name,
        "product_desc": item.product_desc or "",
        "product_code": item.product_code,
        "bom_json": item.bom_json or [],
        "primary_image_base64": base64.b64encode(item.primary_image_data).decode("utf-8") if item.primary_image_data else None,
        "primary_image_mime": item.primary_image_mime,
        "primary_image_filename": item.primary_image_filename,
        "group_slug": item.group_slug,
        "subcategory_slug": item.subcategory_slug,
    }
    
    # Just test the JavaScript part that loads archived data
    test_js = """
    {% if archived_product %}
    const archivedData = {{ archived_product|tojson }};
    console.log("Archived data loaded:", archivedData);
    if (archivedData.bom_json) {
        console.log("BOM items:", archivedData.bom_json.length);
    }
    {% else %}
    console.log("No archived product");
    {% endif %}
    """
    
    # Simulate rendering
    from jinja2 import Template
    tmpl = Template(test_js)
    result = tmpl.render(archived_product=archive_payload)
    print(result)
    print("\n" + "="*50)
    print("✓ Template rendering successful!")
    if 'const archivedData' in result:
        print('✓ archivedData variable assigned')
    if '24003001' in result:
        print('✓ BOM data present')
