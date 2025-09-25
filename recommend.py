"""
AI Recommendation Engine Lambda Function
=======================================

Purpose: Generates personalized fashion recommendations using multimodal AI

Key Features:
- Multimodal embeddings (Amazon Titan Image+Text model)
- Vector similarity search in OpenSearch Serverless
- Gender-aware recommendations (Men/Women/Unisex filtering)
- Article type consistency (Dress→Dress, Jeans→Jeans)
- Smart fallback hierarchy: strict type → subcategory → general
- Presigned URL generation for secure image access
- Deduplication and result optimization

Input: Person image + clothing context + optional filters
Output: Ranked list of similar fashion items with try-on capability
AI Models: Amazon Titan Multimodal Embeddings, OpenSearch kNN
"""

import boto3
import json
import base64
import os
import logging
from opensearchpy import OpenSearch, RequestsHttpConnection
from requests_aws4auth import AWS4Auth

rekognition = boto3.client('rekognition') 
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
def normalize_article_type(t: str) -> str:
    """Map common variants to the exact values stored in OpenSearch (Kaggle-style)."""
    if not t:
        return ""
    x = t.strip().lower()
    if x in ("tshirt", "t-shirts", "t-shirt", "tee", "tees", "shirt", "shirts"): return "Tshirts"
    #if x in ("shirt", "shirts"):                                return "Shirts"
    if x in ("jean", "jeans", "denim"):                         return "Jeans"
    if x in ("trouser", "trousers", "pants", "chinos", "chino"):return "Trousers"
    if x in ("hoodie", "hoodies"):                              return "Hoodies"
    if x in ("jacket", "jackets", "coat", "coats"):             return "Jackets"
    if x in ("sweater", "sweaters", "jumper", "jumpers"):       return "Sweaters"
    if x in ("dress", "dresses"):                               return "Dress"
    if x in ("skirt", "skirts"):                                 return "Skirts"
    if x in ("legging", "leggings"):                             return "Leggings"
    if x in ("sneaker", "sneakers"):                            return "Sneakers"
    return x.capitalize()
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
    """Analyze user's style using multimodal embedding (kept for future use)"""
    try:
        person_base64 = base64.b64encode(person_image_data).decode('utf-8')
        style_prompt = (
            "Analyze this person's style and appearance. Consider: "
            "Color preferences; Style (casual, formal, trendy); "
            "Body type compatibility; Season appropriateness."
        )
        embedding = get_multimodal_embedding(
            bedrock_client,
            image_base64=person_base64,
            text=style_prompt
        )
        return {
            "embedding": embedding,
            "preferred_colors": ["blue", "black", "white"],
            "style_type": "casual"
        }
    except Exception as e:
        logger.error(f"Error analyzing user style: {e}")
        return None

def search_similar_products(opensearch_client, embedding, clothing_type=None, garment_type=None,
                            num_results=12, filters=None, article_type_hint=None, gender_hint=None):
    """
    kNN -> restrict by garment (category/type) -> strict filter -> fallback.
    Honors optional filters: color, min_price/max_price, article_hint, and article_type_hint (strict).
    """
    try:
        # local normalizer so this function is self-contained
        def _norm(t: str) -> str:
            if not t: return ""
            x = t.strip().lower()
            if x in ("tshirt", "t-shirts", "t-shirt", "tee", "tees", "shirt", "shirts"): return "Tshirts"
            if x in ("top", "tops"):                                return "Top"
            #if x in ("shirt", "shirts"):                                return "Shirts"
            if x in ("jean", "jeans", "denim"):                          return "Jeans"
            if x in ("trouser", "trousers", "pants", "chinos", "chino"): return "Trousers"
            if x in ("hoodie", "hoodies"):                               return "Hoodies"
            if x in ("jacket", "jackets", "coat", "coats"):              return "Jackets"
            if x in ("sweater", "sweaters", "jumper", "jumpers"):        return "Sweaters"
            if x in ("dress", "dresses"):                                 return "Dress"
            if x in ("skirt", "skirts"):                                  return "Skirts"
            if x in ("legging", "leggings"):                              return "Leggings"
            if x in ("sneaker", "sneakers"):                              return "Sneakers"
            return x.capitalize()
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
            "FULL_BODY":  "Dress",
            "FOOTWEAR":   "Sneakers",
        }
        allowed_types_map = {
            "LOWER_BODY": ["Jeans", "Trousers", "Shorts", "Skirts", "Leggings", "Track Pants"],
            "UPPER_BODY": ["Top", "Shirts", "Tshirts", "Sweaters", "Sweatshirts", "Jackets", "Blazers", "Coats", "Hoodies"],
            "FULL_BODY":  ["Dress", "Jumpsuits", "Kurtas", "Kurtis", "Gowns"],
            "FOOTWEAR":   ["Sneakers", "Casual Shoes", "Sports Shoes", "Flats", "Heels", "Boots"],
        }
        exclude_categories_default = ["Accessories", "Personal Care", "Free Items"]
        allowed_categories = allowed_categories_map.get(gt, None)
        allowed_types = set([t.lower() for t in allowed_types_map.get(gt, [])])
        # Common query params (defined early so any branch can use them)
        k = max(num_results, 32)
        must_not = [{"terms": {"category": exclude_categories_default}}]
        filter_clauses = []
        color = filters.get("color")
        if color:
            filter_clauses.append({"term": {"color": color}})
        pr_min = filters.get("min_price")
        pr_max = filters.get("max_price")
        if pr_min is not None or pr_max is not None:
            r = {}
            if pr_min is not None: r["gte"] = float(pr_min)
            if pr_max is not None: r["lte"] = float(pr_max)
            filter_clauses.append({"range": {"price": r}})

        # Apply gender filtering to all searches
        gender_should = []
        if gender_hint in ("Men", "Women"):
            filter_clauses.append({"terms": {"gender": [gender_hint, "Unisex"]}})
            gender_should.append({"terms": {"gender": [gender_hint, "Unisex"]}})
    
        # Resolve forced type
        forced_type = None
        if article_type_hint:
            forced_type = _norm(article_type_hint)
            allowed_types = {forced_type.lower()}  # lock to this type
        else:
            t = (clothing_type or "").lower()
            hint = (filters.get("article_hint") or "").lower()
            for cand, keyset in [
                ("Jeans",    ["jean","denim"]),
                ("Tshirts",  ["tshirt","t-shirt","tee"]),
                #("Shirts",   ["shirt"]),
                ("Dress",  ["dress"]),
                ("Skirts",   ["skirt"]),
                ("Trousers", ["trouser","pant","chino"]),
                ("Jackets",  ["jacket","coat"]),
                ("Hoodies",  ["hoodie"]),
            ]:
                if any(kv in t for kv in keyset) or any(kv in hint for kv in keyset):
                    forced_type = cand
                    break
        # STRICT same-type and gender branch
        if forced_type:
            strict_must = [{"term": {"article_type": forced_type}}]
            if allowed_categories:
                strict_must.append({"terms": {"category": allowed_categories}})
            # Add gender requirement for gender-specific items
            if gender_hint == "Women" and forced_type in ["Dress", "Skirts", "Blouses"]:
                strict_must.append({"term": {"gender": "Women"}})
            elif gender_hint == "Men" and forced_type in ["Shirts", "Tshirts", "Trousers", "Jeans", "Hoodies", "Jackets"]:
                strict_must.append({"terms": {"gender": ["Men", "Unisex"]}})
            elif gender_hint == "Women" and forced_type in ["Tshirts", "Jeans", "Trousers"]:
                strict_must.append({"terms": {"gender": ["Women", "Unisex"]}})
            
            strict_query = {
                "size": num_results,
                "query": {
                    "bool": {
                        "must": strict_must + [{
                            "knn": {"embedding": {"vector": embedding, "k": k}}
                        }],
                        "filter": filter_clauses,
                        "must_not": must_not,
                        "should": gender_should,
                        "minimum_should_match": 0
                    }
                }
            }
            logger.info(f"[STRICT] article_type='{forced_type}', gender='{gender_hint}' with universal gender filtering")
            resp2 = opensearch_client.search(index=INDEX_NAME, body=strict_query)
            return resp2.get('hits', {}).get('hits', [])
        # ---- Stage 1: broad kNN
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
        target_type = max(type_counts.items(), key=lambda kv: kv[1])[0] if type_counts else default_type_map.get(gt, None)
        # ---- Subcategory hint from garment_type
        target_subcat = None
        if gt.startswith("LOWER"): target_subcat = "Bottomwear"
        elif gt.startswith("UPPER"): target_subcat = "Topwear"
        elif gt in ("FULL_BODY", "DRESS"): target_subcat = "Dresses"
        elif "FOOT" in gt: target_subcat = "Footwear"
        logger.info(f"Chosen type: {target_type}, subcat: {target_subcat}, allowed_categories: {allowed_categories}")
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
                        "must_not": must_not,
                        "should": gender_should,
                        "minimum_should_match": 0
                    }
                }
            }
            logger.info(f"[2] Strict filter article_type='{target_type}' + filters")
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
                        "must_not": must_not,
                        "should": gender_should,
                        "minimum_should_match": 0
                    }
                }
            }
            logger.info(f"[3] Subcategory fallback '{target_subcat}' + filters")
            resp3 = opensearch_client.search(index=INDEX_NAME, body=sub_query)
            sub_hits = resp3.get('hits', {}).get('hits', [])
            if sub_hits:
                return sub_hits
        logger.info("[4] Returning filtered kNN hits as fallback.")
        return filtered_hits[:num_results] if filtered_hits else hits[:num_results]
    except Exception as e:
        logger.error(f"Search error: {e}", exc_info=True)
        return []
    
def detect_user_gender_from_person_b64(person_image_base64: str):
    """Return 'Men' or 'Women' using Rekognition (None if low confidence / not found)."""
    try:
        img_bytes = base64.b64decode(person_image_base64)
        resp = rekognition.detect_faces(Image={'Bytes': img_bytes}, Attributes=['ALL'])
        faces = resp.get('FaceDetails') or []
        if not faces:
            return None
        # Pick the face with highest confidence
        face = max(faces, key=lambda f: f.get('Confidence', 0))
        g = face.get('Gender', {})
        val = (g.get('Value') or '').lower()
        conf = float(g.get('Confidence') or 0)
        if conf >= 80:
            if val == 'male':
                return 'Men'
            if val == 'female':
                return 'Women'
        return None
    except Exception as e:
        logger.warning(f"Gender detection failed: {e}")
        return None

def lambda_handler(event, context):
    """Lambda handler for recommendations"""
    logger.info("=== RECOMMENDATION FUNCTION STARTED ===")
    logger.info(f"Event received: {json.dumps(event)}")
    try:
        # Initialize clients
        bedrock = boto3.client('bedrock-runtime')
        opensearch_client = get_opensearch_client()
        logger.info(f"OpenSearch endpoint: {os.environ.get('OPENSEARCH_ENDPOINT')}")
        # Parse request
        body = json.loads(event.get('body', '{}'))
        logger.info(f"Request body: {json.dumps(body)}")
        user_id = body.get('user_id')
        person_image_base64 = body.get('person_image')
        clothing_type = body.get('clothing_type', '').lower()
        garment_type = body.get('garment_type', '')
        clothing_image_base64 = body.get('clothing_image')
        filters = body.get('filters', {}) or {}
        color = filters.get('color')
        min_price = filters.get('min_price')
        max_price = filters.get('max_price')
        article_hint = filters.get('article_hint')
        clothing_dataset_key = body.get('clothing_dataset_key')
        article_type_hint = body.get('article_type_hint')  # optional UI hint
        logger.info(f"Processing recommendations - User: {user_id}, Clothing type: {clothing_type}")
        # Verify OpenSearch connection
        try:
            exists = opensearch_client.indices.exists(index=INDEX_NAME)
            logger.info(f"OpenSearch index exists: {exists}")
            if not exists:
                logger.error(f"Index '{INDEX_NAME}' not found.")
                raise RuntimeError(f"Missing index '{INDEX_NAME}'")
            count_response = opensearch_client.count(index=INDEX_NAME)
            logger.info(f"Number of documents in index: {count_response.get('count')}")
        except Exception as e:
            logger.error(f"Error checking OpenSearch index: {str(e)}", exc_info=True)
            raise
        # Must have the person image
        if not person_image_base64:
            logger.error("No person image provided")
            raise ValueError("Person image is required")
        # NEW: infer gender (Men/Women) from the user's face for recommendation boosting
        user_gender_hint = detect_user_gender_from_person_b64(person_image_base64)
        logger.info(f"User gender hint: {user_gender_hint}")

        # If we got a dataset key, try to fetch the item's article_type to hard-lock type
        if clothing_dataset_key and not article_type_hint:
            try:
                q = {"size": 1, "query": {"term": {"image_url": clothing_dataset_key}}}
                got = opensearch_client.search(index=INDEX_NAME, body=q)
                hit = (got.get("hits", {}).get("hits", []) or [None])[0]
                if hit:
                    article_type_hint = hit["_source"].get("article_type")
                    logger.info(f"Resolved article_type_hint='{article_type_hint}' from dataset key")
            except Exception as e:
                logger.warning(f"Could not resolve article_type from dataset key '{clothing_dataset_key}': {e}")
        # Build embedding (prefer dataset key image, then clothing base64, then person image)
        embedding = None
        if clothing_dataset_key and DATASET_BUCKET:
            try:
                obj = s3.get_object(Bucket=DATASET_BUCKET, Key=clothing_dataset_key)
                img_b64 = base64.b64encode(obj['Body'].read()).decode('utf-8')
                logger.info(f"Using dataset image for embedding: {clothing_dataset_key}")
                embedding = get_multimodal_embedding(
                    bedrock_client=bedrock,
                    image_base64=img_b64,
                    text=None
                )
            except Exception as e:
                logger.warning(f"Could not load dataset key {clothing_dataset_key}: {e}")
        if not embedding and clothing_image_base64:
            logger.info("Generating embedding from clothing image (base64)…")
            embedding = get_multimodal_embedding(
                bedrock_client=bedrock,
                image_base64=clothing_image_base64,
                text=None
            )
        if not embedding:
            logger.info("Falling back to person image with garment prompt")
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
            },
            article_type_hint=article_type_hint,
            num_results=12,
            gender_hint=user_gender_hint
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
        # Format recommendations with deduplication
        recommendations = []
        seen_ids = set()
        for hit in results:
            source = hit['_source']
            product_id = source.get('product_id')
            
            # Skip duplicates
            if product_id in seen_ids:
                continue
            seen_ids.add(product_id)
            
            image_key = source.get('image_url') or source.get('imageKey') or ''
            image_url = image_key
            
            # Validate image_key exists
            if not image_key:
                logger.warning(f"No image_key for product {product_id}")
                continue
                
            if image_key and DATASET_BUCKET and not image_key.startswith('http'):
                try:
                    # Check if image exists in S3
                    s3.head_object(Bucket=DATASET_BUCKET, Key=image_key)
                    image_url = s3.generate_presigned_url(
                        'get_object',
                        Params={'Bucket': DATASET_BUCKET, 'Key': image_key},
                        ExpiresIn=3600
                    )
                    logger.info(f"Generated presigned URL for {image_key}")
                except Exception as e:
                    logger.error(f"Image not accessible: {image_key} - {e}")
                    continue  # Skip items with inaccessible images
            rec_item = {
                'id':        product_id,
                'name':      source.get('name') or source.get('productDisplayName'),
                'category':  source.get('category') or source.get('masterCategory'),
                'type':      source.get('article_type') or source.get('articleType'),
                'color':     source.get('color') or source.get('baseColour'),
                'price':     source.get('price', 0),
                'image_url': image_url,
                'image_key': image_key,
                'score':     hit.get('_score', 0)
            }
            logger.info(f"Recommendation item: id={product_id}, image_key='{image_key}'")
            recommendations.append(rec_item)
            
            # Stop once we have enough unique recommendations
            if len(recommendations) >= 12:
                break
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


