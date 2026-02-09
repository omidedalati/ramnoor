#!/usr/bin/env python3
import sys, os, uuid
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app import app, db
from core.models import User
from core.archive_service import archive_product, get_archive_item, recompute_archives_for_dataset_update
from core.admin_service import save_table, FILES
import pandas as pd

with app.app_context():
    db.create_all()
    u = User.query.filter_by(username='mousavi').first()
    if not u:
        u = User(username='mousavi', role='admin', is_active=True)
        u.set_password('123456')
        db.session.add(u)
        db.session.commit()

    ds_key='rebar'
    meta=FILES[ds_key]
    key_col=meta['key_col']
    name_col=meta['name_col']
    price_col=(meta.get('price_cols') or [None])[0]

    df = pd.DataFrame([{key_col: 'TESTKEY01', name_col: 'Test Item', price_col: 100.0}])
    save_table(ds_key, df, user='mousavi')

    bom = [{'line_key':'l1','dataset_key':ds_key,'item_key':'TESTKEY01','qty':2,'unit_price':100.0}]
    code = f"TMP-{str(uuid.uuid4())[:8]}"
    arch = archive_product(product_id=None, product_code=code, product_name='Recompute Test', product_desc='testing', group_slug='test_group', subcategory_slug=None, primary_image_data=None, primary_image_filename='', primary_image_mime='image/jpeg', bom_json=bom, final_price=200.0, total_weight_kg=1.0)
    print('created arch id', arch.id, 'initial final', arch.final_price, 'bom', arch.bom_json)

    df2 = pd.DataFrame([{key_col: 'TESTKEY01', name_col: 'Test Item', price_col: 150.0}])
    save_table(ds_key, df2, user='mousavi')
    print('saved dataset with price 150')

    updated_count = recompute_archives_for_dataset_update(ds_key, ['TESTKEY01'])
    print('updated_count', updated_count)
    updated = get_archive_item(arch.id)
    print('after recompute id', updated.id, 'final', updated.final_price, 'bom', updated.bom_json)
