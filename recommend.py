import boto3
import json
import base64
import os
import logging
from opensearchpy import OpenSearch, RequestsHttpConnection
from requests_aws4auth import AWS4Auth

INDEX_NAME = os.environ.get('INDEX_NAME', 'fashion-products')

# Enhanced logging setup
logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3 = boto3.client('s3')
DATASET_BUCKET = (
    os.environ.get('DATASET_BUCKET_NAME')
    or os.environ.get('DATASET_BUCKET')   # fallback for older templates
)

# Add CloudWatch handler if not already present
if not logger.handlers:
    cloudwatch_handler = logging.StreamHandler()
    cloudwatch_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
    logger.addHandler(cloudwatch_handler)

def get_opensearch_client():
    """Initialize OpenSearch Serverless client"""
    try:
        opensearch_endpoint = os.environ.get('OPENSEARCH_ENDPOINT')
        if not opensearch_endpoint:
            raise ValueError("OPENSEARCH_ENDPOINT environment variable not set")
            
        host = opensearch_endpoint.replace('https://', '')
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

def get_multimodal_embedding(bedrock_client, image_base64=None, text=None):
    """Get embedding using Titan Multimodal Embeddings"""
    try:
        request_body = {
            "inputImage": image_base64 if image_base64 else None,
            "inputText": text if text else None
        }

        response = bedrock_client.invoke_model(
            modelId="amazon.titan-embed-image-v1",
            contentType="application/json",
            accept="application/json",
            body=json.dumps(request_body)
        )
        response_body = json.loads(response.get('body').read())
        return response_body.get('embedding')
    except Exception as e:
        logger.error(f"Error getting multimodal embedding: {e}")
        return None

def analyze_user_style(person_image_data, bedrock_client):
    """Analyze user's style using multimodal embedding"""
    try:
        # Convert image data to base64
        person_base64 = base64.b64encode(person_image_data).decode('utf-8')
        
        # Get embedding for the image with style analysis prompt
        style_prompt = """
        Analyze this person's style and appearance. Consider:
        - Color preferences
        - Style (casual, formal, trendy)
        - Body type compatibility
        - Season appropriateness
        """
        
        embedding = get_multimodal_embedding(
            bedrock_client,
            image_base64=person_base64,
            text=style_prompt
        )
        
        return {
            "embedding": embedding,
            "preferred_colors": ["blue", "black", "white"],  # Default colors
            "style_type": "casual"
        }
    except Exception as e:
        logger.error(f"Error analyzing user style: {e}")
        return None

def search_similar_products(opensearch_client, embedding, clothing_type=None, garment_type=None, num_results=12, filters=None):
    """
    kNN -> restrict by garment (category/type) -> strict filter -> fallback.
    Honors optional filters: color, min_price/max_price, article_hint.
    """
    try:
        filters = filters or {}
        gt = (garment_type or "").upper()
        allowed_categories_map = {
            "LOWER_BODY": ["Apparel"],
            "UPPER_BODY": ["Apparel"],
            "FULL_BODY":  ["Apparel"],
            "FOOTWEAR":   ["Footwear"],
        }
        default_type_map = {
            "LOWER_BODY": "Jeans",
            "UPPER_BODY": "Shirts",
            "FULL_BODY":  "Dresses",
            "FOOTWEAR":   "Sneakers",
        }
        allowed_types_map = {
            "LOWER_BODY": ["Jeans", "Trousers", "Shorts", "Skirts", "Leggings", "Track Pants"],
            "UPPER_BODY": ["Shirts", "Tshirts", "Tops", "Sweaters", "Sweatshirts", "Jackets", "Blazers", "Coats", "Hoodies"],
            "FULL_BODY":  ["Dresses", "Jumpsuits", "Kurtas", "Kurtis", "Gowns"],
            "FOOTWEAR":   ["Sneakers", "Casual Shoes", "Sports Shoes", "Flats", "Heels", "Boots"],
        }
        exclude_categories_default = ["Accessories", "Personal Care", "Free Items"]
        allowed_categories = allowed_categories_map.get(gt, None)
        allowed_types = set([t.lower() for t in allowed_types_map.get(gt, [])])
        # Force by user text (either clothing_type or NEW: article_hint)
        forced_type = None
        t = (clothing_type or "").lower()
        hint = (filters.get("article_hint") or "").lower()
        for cand, keyset in [
            ("Jeans",    ["jean","denim"]),
            ("Tshirts",  ["tshirt","t-shirt","tee"]),
            ("Shirts",   ["shirt"]),
            ("Dresses",  ["dress"]),
            ("Skirts",   ["skirt"]),
            ("Trousers", ["trouser","pant","chino"]),
        ]:
            if any(k in t for k in keyset) or any(k in hint for k in keyset):
                forced_type = cand
                break
        # ---- Stage 1: broad kNN
        k = max(num_results, 32)
        knn_query = {"size": k, "query": {"knn": {"embedding": {"vector": embedding, "k": k}}}}
        logger.info(f"[1] kNN broad: {json.dumps(knn_query)[:800]}...")
        resp = opensearch_client.search(index=INDEX_NAME, body=knn_query)
        hits = resp.get('hits', {}).get('hits', [])
        # ---- Filter stage-1 hits to allowed categories
        def is_allowed(src):
            cat = (src.get("category") or "").strip()
            if cat in exclude_categories_default:
                return False
            if allowed_categories is None:
                return True
            return cat in allowed_categories
        filtered_hits = [h for h in hits if is_allowed(h.get("_source", {}))]
        # ---- Count article types (restricted to allowed_types)
        type_counts = {}
        for h in filtered_hits:
            at = (h.get("_source", {}).get("article_type") or "").strip()
            if not at:
                continue
            if allowed_types and at.lower() not in allowed_types:
                continue
            type_counts[at] = type_counts.get(at, 0) + 1
        logger.info(f"Article type counts (filtered): {type_counts}")
        # ---- Pick a target type
        target_type = forced_type or (max(type_counts.items(), key=lambda kv: kv[1])[0] if type_counts else default_type_map.get(gt, None))
        # ---- Subcategory hint from garment_type
        target_subcat = None
        if gt.startswith("LOWER"): target_subcat = "Bottomwear"
        elif gt.startswith("UPPER"): target_subcat = "Topwear"
        elif gt in ("FULL_BODY", "DRESS"): target_subcat = "Dresses"
        elif "FOOT" in gt: target_subcat = "Footwear"
        logger.info(f"Forced type: {forced_type}, chosen type: {target_type}, subcat: {target_subcat}, allowed_categories: {allowed_categories}")
        must_not = [{"terms": {"category": exclude_categories_default}}]
        # ---- Build optional filter clauses (NEW)
        filter_clauses = []
        color = filters.get("color")
        if color:
            # color field is keyword; Title Case like "Blue", "Black", etc.
            filter_clauses.append({"term": {"color": color}})
        pr_min = filters.get("min_price")
        pr_max = filters.get("max_price")
        if pr_min is not None or pr_max is not None:
            r = {}
            if pr_min is not None: r["gte"] = float(pr_min)
            if pr_max is not None: r["lte"] = float(pr_max)
            filter_clauses.append({"range": {"price": r}})
        # ---- Stage 2: strict article_type (+category) (+filters)
        if target_type:
            strict_must = [{"term": {"article_type": target_type}}]
            if allowed_categories: strict_must.append({"terms": {"category": allowed_categories}})
            strict_query = {
                "size": num_results,
                "query": {
                    "bool": {
                        "must": strict_must + [{
                            "knn": {"embedding": {"vector": embedding, "k": k}}
                        }],
                        "filter": filter_clauses,
                        "must_not": must_not
                    }
                }
            }
            logger.info(f"[2] Strict filter article_type='{target_type}' + filters: {json.dumps(strict_query)[:800]}")
            resp2 = opensearch_client.search(index=INDEX_NAME, body=strict_query)
            strict_hits = resp2.get('hits', {}).get('hits', [])
            if strict_hits:
                return strict_hits
        # ---- Fallback: subcategory (+filters)
        if target_subcat:
            sub_must = [{"term": {"subcategory": target_subcat}}]
            if allowed_categories: sub_must.append({"terms": {"category": allowed_categories}})
            sub_query = {
                "size": num_results,
                "query": {
                    "bool": {
                        "must": sub_must + [{
                            "knn": {"embedding": {"vector": embedding, "k": k}}
                        }],
                        "filter": filter_clauses,
                        "must_not": must_not
                    }
                }
            }
            logger.info(f"[3] Subcategory fallback '{target_subcat}' + filters: {json.dumps(sub_query)[:800]}")
            resp3 = opensearch_client.search(index=INDEX_NAME, body=sub_query)
            sub_hits = resp3.get('hits', {}).get('hits', [])
            if sub_hits:
                return sub_hits
        logger.info("[4] Returning filtered kNN hits as fallback.")
        return filtered_hits[:num_results] if filtered_hits else hits[:num_results]
    except Exception as e:
        logger.error(f"Search error: {e}", exc_info=True)
        return []



def lambda_handler(event, context):
    """Lambda handler for recommendations"""
    logger.info("=== RECOMMENDATION FUNCTION STARTED ===")
    logger.info(f"Event received: {json.dumps(event)}")
    
    try:
        # Initialize clients
        bedrock = boto3.client('bedrock-runtime')
        opensearch_client = get_opensearch_client()
        
        # Log OpenSearch endpoint
        logger.info(f"OpenSearch endpoint: {os.environ.get('OPENSEARCH_ENDPOINT')}")
        
        # Parse request
        body = json.loads(event.get('body', '{}'))
        logger.info(f"Request body: {json.dumps(body)}")
        
        user_id = body.get('user_id')
        person_image_base64 = body.get('person_image')
        clothing_type = body.get('clothing_type', '').lower()
        garment_type = body.get ('garment_type', '')
        clothing_image_base64 = body.get('clothing_image')
        filters = body.get('filters', {}) or {}
        color = filters.get('color')
        min_price = filters.get('min_price')
        max_price = filters.get('max_price')
        article_hint = filters.get('article_hint')
        
        logger.info(f"Processing recommendations - User: {user_id}, Clothing type: {clothing_type}")
        
        # Verify OpenSearch connection
        try:
            # For opensearch-py, use keyword arg (Serverless supports exists + count)
            exists = opensearch_client.indices.exists(index=INDEX_NAME)
            logger.info(f"OpenSearch index exists: {exists}")

            if not exists:
                logger.error("Index 'fashion-products' not found.")
                raise RuntimeError("Missing index 'fashion-products'")

            # Get document count
            count_response = opensearch_client.count(index=INDEX_NAME)
            logger.info(f"Number of documents in index: {count_response.get('count')}")
        except Exception as e:
            logger.error(f"Error checking OpenSearch index: {str(e)}", exc_info=True)
            raise
        
        # Decode person image
        if not person_image_base64:
            logger.error("No person image provided")
            raise ValueError("Person image is required")
            
        person_image_data = base64.b64decode(person_image_base64)
        logger.info("Successfully decoded person image")
        
        # Get style analysis and embedding
        # Build embedding (prefer clothing image)
        embedding = None
        if clothing_image_base64:
            logger.info("Generating embedding from clothing image...")
            embedding = get_multimodal_embedding(
                bedrock_client=bedrock,
                image_base64=clothing_image_base64,
                text=None
            )
        else:
            logger.info("No clothing image; falling back to person image with garment prompt")
            embedding = get_multimodal_embedding(
                bedrock_client=bedrock,
                image_base64=person_image_base64,
                text="Focus on visible garment details (fabric, color, cut, category)."
            )
        if not embedding:
            logger.error("No embedding generated")
            raise ValueError("No embedding generated")
        logger.info(f"Embedding length: {len(embedding)}")

        
        # Search for similar products
        logger.info("Searching for similar products...")
        results = search_similar_products(
            opensearch_client,
            embedding,
            clothing_type=clothing_type,
            garment_type=garment_type,
            filters={
                "color": color,
                "min_price": min_price,
                "max_price": max_price,
                "article_hint": article_hint
            }
        )

        
        logger.info(f"Search returned {len(results)} results")
        
        if not results:
            logger.warning("No search results found")
            return {
                'statusCode': 404,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({
                    'message': 'No similar items found',
                    'recommendations': []
                })
            }
        
        # Format recommendations
        recommendations = []
        for hit in results:
            source = hit['_source']
            # Get the stored image key (you indexed "images/<id>.jpg")
            image_key = source.get('image_url') or source.get('imageKey') or ''
            image_url = image_key
            # If it's an S3 key (not already a full URL), presign it so the browser can load it
            if image_key and DATASET_BUCKET and not image_key.startswith('http'):
                try:
                    image_url = s3.generate_presigned_url(
                        'get_object',
                        Params={'Bucket': DATASET_BUCKET, 'Key': image_key},
                        ExpiresIn=3600
                    )
                except Exception as e:
                    logger.warning(f"Could not presign image {image_key}: {e}")

            recommendation = {
                'id':        source.get('product_id'),
                'name':      source.get('name') or source.get('productDisplayName'),
                'category':  source.get('category') or source.get('masterCategory'),
                'type':      source.get('article_type') or source.get('articleType'),
                'color':     source.get('color') or source.get('baseColour'),
                'image_url': image_url,      # for <img src>
                'image_key': image_key,      # for server-side try-on fetch
                'score':     hit.get('_score', 0)
            }
            recommendations.append(recommendation)
            logger.info(f"Added recommendation: {json.dumps(recommendation)}")
        
        response_body = {
            'message': 'Recommendations generated successfully',
            'style_analysis': {
                'preferred_colors': [],
                'style_type': clothing_type or ''
            },
            'recommendations': recommendations
        }
        
        logger.info(f"Returning response: {json.dumps(response_body)}")
        
        return {
            'statusCode': 200,
            'headers': {
                'Access-Control-Allow-Origin': '*',
                'Content-Type': 'application/json'
            },
            'body': json.dumps(response_body)
        }
        
    except Exception as e:
        logger.error(f"Error in recommendations: {str(e)}", exc_info=True)
        return {
            'statusCode': 500,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': str(e)})
        }