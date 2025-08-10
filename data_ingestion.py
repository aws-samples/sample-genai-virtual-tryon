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

# Set up logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

def lambda_handler(event, context):
    try:
        logger.info("🚀 Starting data ingestion process...")
        
        # Initialize clients
        s3 = boto3.client('s3')
        bedrock = boto3.client('bedrock-runtime')
        
        dataset_bucket = os.environ['DATASET_BUCKET']
        opensearch_endpoint = os.environ['OPENSEARCH_ENDPOINT']
        
        # Load dataset
        try:
            logger.info("📥 Loading dataset from S3...")
            response = s3.get_object(Bucket=dataset_bucket, Key='fashion_dataset.csv')
            csv_content = response['Body'].read().decode('utf-8')
            csv_reader = csv.DictReader(StringIO(csv_content))
            
            # Get headers
            logger.info("📋 CSV Headers:")
            headers = csv_reader.fieldnames
            logger.info(str(headers))
            
            # Load data rows once
            data_rows = list(csv_reader)
            
            # Log first row
            if data_rows:
                logger.info("📋 First row sample:")
                logger.info(json.dumps(data_rows[0], indent=2))
            
            # Check S3 contents
            logger.info("📦 S3 bucket contents:")
            s3_contents = s3.list_objects_v2(Bucket=dataset_bucket)
            for item in s3_contents.get('Contents', []):
                logger.info(f"  - {item['Key']}")
            
            # Check image paths
            logger.info("🔍 Checking image paths in CSV:")
            for i, row in enumerate(data_rows[:5]):
                logger.info(f"Row {i + 1} image_url: {row.get('image_url')}")

            # Check S3 images
            logger.info("🔍 Checking images in S3:")
            try:
                s3_images = s3.list_objects_v2(
                    Bucket=dataset_bucket,
                    Prefix='images/',
                    MaxKeys=5
                )
                for item in s3_images.get('Contents', []):
                    logger.info(f"S3 image: {item['Key']}")
            except Exception as e:
                logger.warning(f"Could not list S3 images: {e}")

            # Process fewer items for testing
            max_items = min(50, len(data_rows))
            data_rows = data_rows[:max_items]
            
            logger.info(f"✅ Loaded {len(data_rows)} items from dataset")
            
        except Exception as e:
            logger.error(f"❌ Error loading dataset: {e}")
            return {
                'statusCode': 500,
                'body': json.dumps(f'Error loading dataset: {str(e)}')
            }
        
        # Initialize OpenSearch
        opensearch_client = get_opensearch_client(opensearch_endpoint)
        setup_opensearch_index(opensearch_client, "fashion-products")
        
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
                            index="fashion-products",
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

def create_document(row, description, embedding, index):
    """Create document for OpenSearch indexing"""
    price = 29.99  # default
    if row.get('price'):
        try:
            price_str = str(row['price']).replace('$', '').replace(',', '').strip()
            if price_str and price_str.lower() not in ['nan', 'none', '']:
                price = float(price_str)
        except (ValueError, TypeError):
            pass
    
    clean_product_id = str(row.get('id', index)).replace('/', '_').replace(' ', '_')[:64]
    
    return {
        "product_id": clean_product_id,
        "name": str(row.get('productDisplayName', 'Fashion Item')),
        "category": str(row.get('masterCategory', 'Apparel')),
        "subcategory": str(row.get('subCategory', 'General')),
        "article_type": str(row.get('articleType', 'Clothing')),
        "description": description,
        "price": price,
        "image_url": str(row.get('image_url', f'images/{index}.jpg')),
        "color": str(row.get('baseColour', 'Multi')),
        "season": str(row.get('season', 'All')),
        "usage": str(row.get('usage', 'Casual')),
        "gender": str(row.get('gender', 'Unisex')),
        "embedding": embedding
    }
