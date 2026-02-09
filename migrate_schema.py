#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Schema migration script - Add subcategory_slug to custom_product table
"""

import sqlite3
import os
from pathlib import Path

def run_migration():
    """Add missing columns to custom_product and custom_product_archive tables if they don't exist"""
    
    # Find the database file
    instance_dir = Path(__file__).parent / "instance"
    db_path = instance_dir / "app.db"
    
    if not db_path.exists():
        print(f"❌ Database not found at {db_path}")
        return False
    
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    
    try:
        # Get table info for custom_product
        cursor.execute("PRAGMA table_info(custom_product)")
        columns = {row[1] for row in cursor.fetchall()}
        
        migrations = []
        
        # Check and add missing columns to custom_product
        if 'subcategory_slug' not in columns:
            migrations.append("ALTER TABLE custom_product ADD COLUMN subcategory_slug VARCHAR(64)")
            print("Adding: subcategory_slug column to custom_product")
        
        if 'primary_attachment_id' not in columns:
            migrations.append("ALTER TABLE custom_product ADD COLUMN primary_attachment_id INTEGER")
            print("Adding: primary_attachment_id column to custom_product")
        
        # Get table info for custom_product_archive
        cursor.execute("PRAGMA table_info(custom_product_archive)")
        archive_columns = {row[1] for row in cursor.fetchall()}
        
        # Check and add missing columns to custom_product_archive
        if 'overhead_percent' not in archive_columns:
            migrations.append("ALTER TABLE custom_product_archive ADD COLUMN overhead_percent FLOAT NOT NULL DEFAULT 0.0")
            print("Adding: overhead_percent column to custom_product_archive")

        archive_new_cols = [
            ("customer_name", "VARCHAR(255)"),
            ("supervisor_id", "INTEGER"),
            ("margin_json", "JSON"),
            ("profit_total", "FLOAT DEFAULT 0.0"),
            ("weight_obligation", "FLOAT DEFAULT 0.0"),
            ("weight_obligation_markup", "FLOAT DEFAULT 0.0"),
            ("market_diff", "FLOAT DEFAULT 0.0"),
            ("dollar_rate", "FLOAT DEFAULT 0.0"),
            ("invoice_total", "FLOAT DEFAULT 0.0"),
            ("status", "VARCHAR(32) NOT NULL DEFAULT 'draft'"),
            ("reuse_count", "INTEGER NOT NULL DEFAULT 0"),
        ]
        for col, ddl in archive_new_cols:
            if col not in archive_columns:
                migrations.append(f"ALTER TABLE custom_product_archive ADD COLUMN {col} {ddl}")
                print(f"Adding: {col} column to custom_product_archive")

        # Get table info for custom_product_settings
        cursor.execute("PRAGMA table_info(custom_product_settings)")
        settings_columns = {row[1] for row in cursor.fetchall()}

        settings_new_cols = [
            ("sheet_press_fee_per_hit", "FLOAT NOT NULL DEFAULT 0.0"),
            ("sheet_bend_big_brake_fee_per_hit", "FLOAT NOT NULL DEFAULT 0.0"),
            ("sheet_bend_big_manual_fee_per_hit", "FLOAT NOT NULL DEFAULT 0.0"),
            ("sheet_bend_small_brake_fee_per_hit", "FLOAT NOT NULL DEFAULT 0.0"),
            ("sheet_bend_small_manual_fee_per_hit", "FLOAT NOT NULL DEFAULT 0.0"),
        ]
        for col, ddl in settings_new_cols:
            if col not in settings_columns:
                migrations.append(f"ALTER TABLE custom_product_settings ADD COLUMN {col} {ddl}")
                print(f"Adding: {col} column to custom_product_settings")

        # Ensure customer_order table exists
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='customer_order'")
        if cursor.fetchone() is None:
            migrations.append(
                """
                CREATE TABLE customer_order (
                    id INTEGER PRIMARY KEY,
                    archive_id INTEGER NOT NULL,
                    customer_name VARCHAR(255) NOT NULL,
                    supervisor_id INTEGER NOT NULL,
                    order_status VARCHAR(32) NOT NULL DEFAULT 'invoiced',
                    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(archive_id) REFERENCES custom_product_archive(id),
                    FOREIGN KEY(supervisor_id) REFERENCES user(id)
                )
                """.strip()
            )
            migrations.append("CREATE INDEX ix_customer_order_customer_created ON customer_order (customer_name, created_at)")
            print("Creating: customer_order table and index")
        else:
            cursor.execute("PRAGMA table_info(customer_order)")
            order_columns = {row[1] for row in cursor.fetchall()}
            if "snapshot_json" not in order_columns:
                migrations.append("ALTER TABLE customer_order ADD COLUMN snapshot_json JSON")
                print("Adding: snapshot_json column to customer_order")
        
        if migrations:
            for migration in migrations:
                print(f"Running: {migration}")
                cursor.execute(migration)
                conn.commit()
            print("✅ Migration completed successfully")
            return True
        else:
            print("ℹ️  Database schema is already up to date")
            return True
            
    except sqlite3.OperationalError as e:
        print(f"❌ Migration error: {e}")
        conn.rollback()
        return False
    finally:
        conn.close()

if __name__ == "__main__":
    success = run_migration()
    exit(0 if success else 1)
