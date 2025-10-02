#!/usr/bin/env python3
"""
Quick Analytics - Simple one-liners for common queries
"""

import boto3
import toml
import os
from collections import Counter
from datetime import datetime, timedelta

def get_config():
    """Read configuration from samconfig.toml"""
    config_path = os.path.join(os.path.dirname(__file__), 'samconfig.toml')
    
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"samconfig.toml not found at {config_path}")
    
    config = toml.load(config_path)
    stack_name = config['default']['deploy']['parameters']['stack_name']
    region = config['default']['deploy']['parameters']['region']
    
    return stack_name, region

def get_table():
    stack_name, region = get_config()
    table_name = f"{stack_name}-virtual-tryon-analytics"
    print(f" Using table: {table_name}")
    return boto3.resource('dynamodb', region_name=region).Table(table_name)

def get_all_records():
    """Get all records from the table"""
    table = get_table()
    response = table.scan()
    return response['Items']

# Quick Analytics Functions
def garment_breakdown():
    """Show breakdown by garment category"""
    records = get_all_records()
    categories = [r.get('garment_category', 'Unknown') for r in records]
    breakdown = Counter(categories)
    
    print("CLOTHING CATEGORIES:")
    for category, count in breakdown.most_common():
        pct = (count / len(records)) * 100
        print(f"   {category:15} {count:3d} ({pct:4.1f}%)")

def most_popular_dataset_items():
    """Show most popular dataset items that were tried on (store's popular clothing)"""
    records = get_all_records()
    dataset_records = [r for r in records if r.get('clothing_source') == 'dataset']
    
    if not dataset_records:
        print("POPULAR CLOTHING FROM RETAILER: No dataset items found")
        return
    
    filenames = [r.get('clothing_filename', 'Unknown') for r in dataset_records]
    popular = Counter(filenames).most_common(10)
    
    print("MOST POPULAR CLOTHING FROM RETAILER:")
    for filename, count in popular:
        print(f"   {count:3d}x  {filename}")

def dataset_category_breakdown():
    """Show breakdown of dataset items by clothing category"""
    records = get_all_records()
    dataset_records = [r for r in records if r.get('clothing_source') == 'dataset']
    
    if not dataset_records:
        print("DATASET CATEGORIES: No dataset items found")
        return
    
    categories = [r.get('garment_category', 'Unknown') for r in dataset_records]
    breakdown = Counter(categories)
    
    print("RETAIL DATASET CLOTHING CATEGORIES:")
    for category, count in breakdown.most_common():
        pct = (count / len(dataset_records)) * 100
        print(f"   {category:15} {count:3d} ({pct:4.1f}%)")

def upload_vs_dataset():
    """Compare upload vs dataset usage"""
    records = get_all_records()
    sources = [r.get('clothing_source', 'unknown') for r in records]
    breakdown = Counter(sources)
    
    print("PERSONAL UPLOAD TRY-ON vs RETAIL DATASET TRY-ON:")
    for source, count in breakdown.most_common():
        pct = (count / len(records)) * 100
        print(f"   {source:10} {count:3d} ({pct:4.1f}%)")

def recent_activity():
    """Show activity from last 7 days"""
    records = get_all_records()
    
    # Filter last 7 days
    week_ago = int((datetime.now() - timedelta(days=7)).timestamp())
    recent = [r for r in records if int(r.get('timestamp', 0)) >= week_ago]
    
    print(f"LAST 7 DAYS: {len(recent)} try-ons")
    
    if recent:
        # Daily breakdown
        daily = {}
        for record in recent:
            date = record.get('timestamp_readable', '').split(' ')[0]
            if date:
                daily[date] = daily.get(date, 0) + 1
        
        for date in sorted(daily.keys()):
            print(f"   {date}: {daily[date]} tries")

def user_stats():
    """Show user statistics"""
    records = get_all_records()
    users = [r.get('user_id') for r in records]
    unique_users = len(set(users))
    
    print(f"USER STATS:")
    print(f"   Total try-ons: {len(records)}")
    print(f"   Unique users: {unique_users}")
    if unique_users > 0:
        print(f"   Avg per user: {len(records)/unique_users:.1f}")

if __name__ == "__main__":
    print("VIRTUAL TRY-ON QUICK ANALYTICS")
    print("=" * 40)
    
    try:
        user_stats()
        print()
        garment_breakdown()
        print()
        upload_vs_dataset()
        print()
        most_popular_dataset_items()
        print()
        dataset_category_breakdown()
        print()
        recent_activity()
        
    except Exception as e:
        print(f" Error: {e}")
        print("Make sure AWS credentials are configured!")