"""
Fashion Dataset Ingestion Lambda Function
========================================

Purpose: Processes fashion dataset and builds searchable vector index

Key Features:
- Scans S3 bucket for fashion images (PNG, JPG, WEBP)
- Enhanced filename parsing for metadata extraction
- Generates multimodal embeddings for each item
- Creates OpenSearch Serverless index with vector search capabilities
- Batch processing with retry logic and throttling protection
- Realistic price generation based on clothing categories
- Comprehensive error handling and progress tracking

Process Flow:
1. Scan S3 images/ directory
2. Parse filenames for gender, color, article type
3. Generate embeddings using Amazon Titan
4. Index in OpenSearch with kNN vector search
5. Support up to 1000 items with batching
"""

import boto3
import json
import csv
from opensearchpy import OpenSearch, RequestsHttpConnection
from requests_aws4auth import AWS4Auth
import os
from io import StringIO
import logging
import base64
import time
import random
from botocore.exceptions import ClientError
import re

def normalize_article(s: str) -> str:
    k = (s or "").lower().strip()
    if k in ("tee", "t", "tshirt", "t-shirt", "tshirts"): return "Tshirts"
    if k in ("hoodie", "hoodies"): return "Hoodies"
    if k in ("jean", "jeans", "denim"): return "Jeans"
    if k in ("trouser", "trousers", "pants", "chino", "chinos"): return "Trousers"
    if k in ("skirt", "skirts"): return "Skirts"
    if k in ("dress", "dresses"): return "Dress"
    if k in ("sweater", "jumpers", "jumper", "knit", "pullover"): return "Sweaters"
    if k in ("jacket", "jackets"): return "Jackets"
    return k.capitalize() if k else "Clothing"
def infer_subcategory(article_type: str) -> str:
    a = normalize_article(article_type)
    if a in ("Jeans", "Trousers", "Skirts", "Shorts", "Leggings", "Track Pants"):
        return "Bottomwear"
    if a in ("Dress", "Jumpsuits"):
        return "Dresses"
    return "Topwear"
def parse_from_filename(key: str):
    """
    Enhanced parser for complex filenames like: women_blue_long_sleeve_elegant_Dress_029.png
    """
    fname = os.path.basename(key)
    stem = os.path.splitext(fname)[0]
    parts = re.split(r"[_\-]+", stem)
    
    print(f"  Debug: Parsing filename: {fname}")
    print(f"  Debug: Parts: {parts}")
    
    # Detect gender from filename
    gender = "Unisex"
    if len(parts) >= 1:
        first_part = parts[0].lower()
        if first_part in ["ladies", "women", "woman", "female"]:
            gender = "Women"
        elif first_part in ["men", "man", "male", "mens"]:
            gender = "Men"
    
    # Known clothing types (must match your normalize_article function)
    clothing_types = ["dress", "dresses", "tshirt", "tshirts", "jeans", "jacket", "jackets", 
                     "hoodie", "hoodies", "sweater", "sweaters", "top", "tops", "trousers", 
                     "pants", "skirt", "skirts", "shorts", "leggings"]
    
    # Find the clothing type in the parts
    article_raw = "clothing"
    article_index = -1
    
    for i, part in enumerate(parts):
        if part.lower() in clothing_types:
            article_raw = part
            article_index = i
            print(f"  Debug: Found clothing type '{part}' at index {i}")
            break
    
    # Extract color (should be right after gender)
    start_idx = 1 if gender != "Unisex" else 0
    color_raw = parts[start_idx] if len(parts) > start_idx else "Multi"
    
    # Extract descriptive words (between color and clothing type)
    descriptors = []
    if article_index > start_idx + 1:
        descriptors = parts[start_idx + 1:article_index]
        print(f"  Debug: Found descriptors: {descriptors}")
    
    # Get ID (last numeric part)
    pid_raw = parts[-1] if parts and parts[-1].isdigit() else stem
    
    # Build enhanced display name
    color = color_raw.capitalize()
    article = normalize_article(article_raw)
    
    # Create descriptive words with proper capitalization
    style_words = []
    for desc in descriptors:
        if desc.lower() not in ['and', 'the', 'a', 'an']:  # Skip common words
            style_words.append(desc.capitalize())
    
    # Build the full display name
    name_parts = [color]
    name_parts.extend(style_words)
    name_parts.append(article)
    name = " ".join(name_parts)
    
    print(f"  Debug: Generated display name: '{name}'")
    
    return {
        "id": pid_raw,
        "baseColour": color,
        "articleType": article,
        "productDisplayName": name,
        "gender": gender
    }


INDEX_NAME = os.environ.get('INDEX_NAME', 'fashion-products')

# Set up logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

def lambda_handler(event, context):
    try:
        logger.info("🚀 Starting data ingestion process...")

        # Initialize clients
        s3 = boto3.client('s3')
        bedrock = boto3.client('bedrock-runtime')
        
        dataset_bucket = (
            os.environ.get('DATASET_BUCKET')
            or os.environ.get('DATASET_BUCKET_NAME')
        )
        if not dataset_bucket:
            raise RuntimeError("Dataset bucket env var not set (DATASET_BUCKET[_NAME])")
        opensearch_endpoint = os.environ['OPENSEARCH_ENDPOINT']
        
        # Load dataset by scanning S3 images/
        try:
            logger.info(":inbox_tray: Scanning dataset bucket images/ for items...")
            paginator = s3.get_paginator('list_objects_v2')
            pages = paginator.paginate(Bucket=dataset_bucket, Prefix='images/')
            data_rows = []
            for page in pages:
                for obj in page.get('Contents', []):
                    key = obj['Key']
                    if not key.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')):
                        continue
                    meta = parse_from_filename(key)
                    row = {
                        'id': meta['id'],
                        'gender': meta['gender'],
                        'masterCategory': 'Apparel',
                        'subCategory': infer_subcategory(meta['articleType']),
                        'articleType': meta['articleType'],
                        'baseColour': meta['baseColour'],
                        'season': 'All',
                        'usage': 'Casual',
                        'productDisplayName': meta['productDisplayName'],
                        'price': '',                       # let compute_price(...) handle it later
                        'image_url': key                   # <-- THIS IS THE ACTUAL S3 KEY
                    }
                    data_rows.append(row)
            if not data_rows:
                raise RuntimeError("No image files found under images/")
            # Index up to 1000 (tweak as you like)
            max_items = min(1000, len(data_rows))
            data_rows = data_rows[:max_items]
            logger.info(f":white_check_mark: Found {len(data_rows)} image items in s3://{dataset_bucket}/images/")
        except Exception as e:
            logger.error(f":x: Error scanning images: {e}")
            return {
                'statusCode': 500,
                'body': json.dumps(f'Error scanning images: {str(e)}')
            }
  
        # Initialize OpenSearch
        opensearch_client = get_opensearch_client(opensearch_endpoint)
        setup_opensearch_index(opensearch_client, INDEX_NAME)
        
        # Process items in smaller batches
        batch_size = 10
        successful_indexing = 0
        failed_indexing = 0
        
        for i in range(0, len(data_rows), batch_size):
            batch = data_rows[i:i + batch_size]
            logger.info(f"Processing batch {i//batch_size + 1}/{len(data_rows)//batch_size + 1}")
            
            for index, row in enumerate(batch, start=i):
                try:
                    # Create description
                    description = create_embedding_text(row)
                    
                    # Try to get image
                    image_base64 = None
                    if row.get('image_url'):
                        try:
                            image_key = row['image_url']
                            image_response = s3.get_object(Bucket=dataset_bucket, Key=image_key)
                            image_data = image_response['Body'].read()
                            image_base64 = base64.b64encode(image_data).decode('utf-8')
                        except Exception as e:
                            logger.warning(f"⚠️ Could not load image for item {index}: {e}")
                    
                    # Get embedding
                    embedding = get_multimodal_embedding(
                        text=description,
                        image_base64=image_base64,
                        bedrock_client=bedrock
                    )
                    
                    if embedding:
                        # Create and index document
                        doc = create_document(row, description, embedding, index)
                        opensearch_client.index(
                            index=INDEX_NAME,
                            body=doc
                        )
                        successful_indexing += 1
                        logger.info(f"✅ Processed item {index + 1}/{max_items}")
                    else:
                        failed_indexing += 1
                        logger.warning(f"⚠️ No embedding for item {index}")
                        
                except Exception as e:
                    failed_indexing += 1
                    logger.error(f"❌ Error processing item {index}: {e}")
                    continue
            
            # Log batch progress
            logger.info(f"Batch complete: {successful_indexing} successful, {failed_indexing} failed")
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Data ingestion completed! 🎉',
                'indexed_items': successful_indexing,
                'failed_items': failed_indexing,
                'total_processed': successful_indexing + failed_indexing,
                'success_rate': f"{(successful_indexing/(successful_indexing + failed_indexing))*100:.1f}%"
            })
        }
        
    except Exception as e:
        logger.error(f"💥 Critical error: {e}")
        return {
            'statusCode': 500,
            'body': json.dumps(f'Critical error: {str(e)}')
        }
            

def get_opensearch_client(endpoint):
    """Initialize OpenSearch Serverless client"""
    try:
        host = endpoint.replace('https://', '')
        region = os.environ.get('AWS_REGION', 'us-east-1')
        service = 'aoss'
        credentials = boto3.Session().get_credentials()
        awsauth = AWS4Auth(
            credentials.access_key, 
            credentials.secret_key,
            region, 
            service, 
            session_token=credentials.token
        )
        
        client = OpenSearch(
            hosts=[{'host': host, 'port': 443}],
            http_auth=awsauth,
            use_ssl=True,
            verify_certs=True,
            connection_class=RequestsHttpConnection,
            pool_maxsize=20,
            timeout=30
        )
        
        return client
    except Exception as e:
        logger.error(f"Error creating OpenSearch client: {e}")
        raise

def setup_opensearch_index(client, index_name):
    """Create OpenSearch index with vector search capabilities"""
    index_body = {
        "settings": {
            "index": {
                "knn": True,
                "knn.algo_param.ef_search": 100
            }
        },
        "mappings": {
            "properties": {
                "product_id": {"type": "keyword"},
                "name": {"type": "text"},
                "category": {"type": "keyword"},
                "subcategory": {"type": "keyword"},
                "article_type": {"type": "keyword"},
                "description": {"type": "text"},
                "price": {"type": "float"},
                "image_url": {"type": "keyword"},
                "color": {"type": "keyword"},
                "season": {"type": "keyword"},
                "usage": {"type": "keyword"},
                "gender": {"type": "keyword"},
                "embedding": {
                    "type": "knn_vector",
                    "dimension": 1024,
                    "method": {
                        "name": "hnsw",
                        "space_type": "cosinesimil",
                        "engine": "nmslib",
                        "parameters": {
                            "ef_construction": 128,
                            "m": 24
                        }
                    }
                }
            }
        }
    }
    try:
        # Delete existing index if it exists
        if client.indices.exists(index=index_name):
            client.indices.delete(index=index_name)
            logger.info(f"🗑️ Deleted existing index: {index_name}")
        
        client.indices.create(index=index_name, body=index_body)
        logger.info(f"✅ Created index: {index_name}")
    except Exception as e:
        logger.error(f"Error creating index: {e}")
        raise

def get_multimodal_embedding(text, image_base64=None, bedrock_client=None):
    """Get embedding using Titan Multimodal Embeddings G1 with retry logic"""
    max_retries = 5
    base_delay = 1  # Base delay in seconds
    
    for attempt in range(max_retries):
        try:
            # Prepare request body
            request_body = {}
            
            # Add text if provided
            if text:
                request_body["inputText"] = text.strip()[:8000]
                
            # Add image if provided
            if image_base64:
                request_body["inputImage"] = image_base64

            # Make request to Bedrock
            response = bedrock_client.invoke_model(
                modelId="amazon.titan-embed-image-v1",
                contentType="application/json",
                accept="application/json",
                body=json.dumps(request_body)
            )
            
            response_body = json.loads(response.get('body').read())
            embedding = response_body.get('embedding')
            
            if embedding:
                logger.info("✅ Successfully generated multimodal embedding")
                return embedding
            else:
                logger.warning("⚠️ No embedding in response")
                return None
                
        except ClientError as e:
            if e.response['Error']['Code'] == 'ThrottlingException':
                if attempt < max_retries - 1:  # Don't sleep on the last attempt
                    delay = (base_delay * (2 ** attempt)) + (random.random() * 0.1)
                    logger.warning(f"⚠️ Rate limited. Retrying in {delay:.2f} seconds... (Attempt {attempt + 1}/{max_retries})")
                    time.sleep(delay)
                    continue
            logger.error(f"❌ Error getting multimodal embedding: {e}")
            return None
        except Exception as e:
            logger.error(f"❌ Error getting multimodal embedding: {e}")
            return None
    
    return None

def create_embedding_text(row):
    """Create comprehensive text for embedding generation"""
    parts = []
    
    if row.get('productDisplayName'):
        parts.append(str(row['productDisplayName']))
    
    if row.get('articleType'):
        parts.append(str(row['articleType']))
    
    if row.get('baseColour') and str(row['baseColour']).lower() not in ['nan', '', 'none']:
        parts.append(f"{row['baseColour']} colored")
    
    if row.get('masterCategory'):
        parts.append(f"{row['masterCategory']} category")
    
    if row.get('subCategory'):
        parts.append(f"{row['subCategory']} subcategory")
    
    if row.get('usage'):
        parts.append(f"for {row['usage']} occasions")
    
    if row.get('season'):
        parts.append(f"{row['season']} season")
    
    if row.get('gender'):
        parts.append(f"for {row['gender']}")
    
    text = ' '.join(parts)
    
    if not text.strip():
        text = "fashion clothing item"
    
    return text.strip()

def create_document(row, description, embedding, idx):
    # Kaggle columns: id, gender, masterCategory, subCategory, articleType, baseColour, season, usage, productDisplayName, ...
    # Image files are PNG in your bucket.
    return {
        "product_id": str(row.get('id')),
        "name": row.get('productDisplayName') or f"Item {row.get('id')}",
        "category": row.get('masterCategory') or "Apparel",
        "subcategory": row.get('subCategory') or "General",
        "article_type": row.get('articleType') or "Clothing",
        "description": description,
        "price": float(row.get('price')) if row.get('price') not in (None,'', '0') else compute_price(row),
        "image_url": row.get('image_url') or f"images/{row.get('id')}.png",
        "color": row.get('baseColour'),
        "season": row.get('season'),
        "usage": row.get('usage'),
        "gender": row.get('gender'),
        "embedding": embedding
    }

def check_image_paths(event, context):
    """Check image paths in dataset"""
    try:
        s3 = boto3.client('s3')
        dataset_bucket = os.environ['DATASET_BUCKET']
        
        # Load dataset
        response = s3.get_object(Bucket=dataset_bucket, Key='fashion_dataset.csv')
        csv_content = response['Body'].read().decode('utf-8')
        csv_reader = csv.DictReader(StringIO(csv_content))
        data_rows = list(csv_reader)
        
        # Check first few rows
        for i, row in enumerate(data_rows[:5]):
            logger.info(f"Row {i + 1}:")
            logger.info(f"  Image URL: {row.get('image_url')}")
            
            # Try to check if image exists
            try:
                s3.head_object(Bucket=dataset_bucket, Key=row.get('image_url', ''))
                logger.info(f"  ✅ Image exists in S3")
            except Exception as e:
                logger.warning(f"  ❌ Image not found in S3: {str(e)}")
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Image path check complete',
                'total_rows': len(data_rows),
                'sample_image_url': data_rows[0].get('image_url') if data_rows else None
            })
        }
    except Exception as e:
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }

def compute_price(row):
    """Return a realistic price based on article/subcategory."""
    article = (row.get('articleType') or '').lower()
    subcat  = (row.get('subCategory') or '').lower()
    base = 40.0
    if any(k in article for k in ['jean', 'trouser', 'chino', 'pant']): base = 55
    elif 'dress' in article or 'dress' in subcat: base = 75
    elif any(k in article for k in ['tshirt', 't-shirt', 'tee']): base = 20
    elif any(k in article for k in ['shirt', 'blouse']): base = 35
    elif any(k in article for k in ['skirt', 'short']): base = 30
    elif any(k in article for k in ['jacket', 'coat', 'hoodie', 'sweater']): base = 65
    elif any(k in article for k in ['shoe', 'sneaker', 'heel', 'boot']): base = 80
    # add small variation by id so same type has varied prices
    try:
        pid = int(row.get('id', 0))
    except:
        pid = 0
    return round(base * (1.0 + ((pid % 11) - 5) * 0.02), 2)
