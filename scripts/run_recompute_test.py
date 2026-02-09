#!/usr/bin/env python3
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app import app, db
from core.models import User
from core.archive_service import archive_product, get_archive_item, recompute_archives_for_dataset_update
from core.admin_service import save_table, FILES
import pandas as pd

def main():
    with app.app_context():
        db.create_all()
        u = User.query.filter_by(username='mousavi').first()
        if not u:
            u = User(username='mousavi', role='admin', is_active=True)
            u.set_password('123456')
            db.session.add(u)
            db.session.commit()
            print('Created mousavi/admin')
        else:
            print('mousavi exists role=', u.role)

        ds_key = 'rebar'
        meta = FILES[ds_key]
        key_col = meta['key_col']
        name_col = meta['name_col']
        price_col = (meta.get('price_cols') or [None])[0]

        # Initial dataset price
        df = pd.DataFrame([{key_col: 'TESTKEY01', name_col: 'Test Item', price_col: 100.0}])
        save_table(ds_key, df, user='mousavi')
        print('Saved dataset with price 100.0')

        # Create archive referencing dataset item
        bom = [{'line_key':'l1','dataset_key':ds_key,'item_key':'TESTKEY01','qty':2,'unit_price':100.0}]
        arch = archive_product(product_id=None, product_code='TEST-RECOMP-3', product_name='Recompute Test', product_desc='testing', group_slug='test_group', subcategory_slug=None, primary_image_data=None, primary_image_filename='', primary_image_mime='image/jpeg', bom_json=bom, final_price=200.0, total_weight_kg=1.0)
        print('Created archive id', arch.id, 'initial final_price', arch.final_price)

        # Update dataset to new price
        df2 = pd.DataFrame([{key_col: 'TESTKEY01', name_col: 'Test Item', price_col: 150.0}])
        save_table(ds_key, df2, user='mousavi')
        print('Updated dataset price to 150.0')

        # Explicitly call recompute (save_table should have triggered it already)
        updated_count = recompute_archives_for_dataset_update(ds_key, ['TESTKEY01'])
        print('recompute_archives_for_dataset_update updated_count=', updated_count)

        updated = get_archive_item(arch.id)
        print('Archive final_price after recompute:', updated.final_price)
        print('Archive BOM first line unit_price:', updated.bom_json[0].get('unit_price'))


if __name__ == '__main__':
    main()
