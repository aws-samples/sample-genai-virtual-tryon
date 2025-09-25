"""
Goal-Oriented Fashion Search Lambda Function
==========================================

Purpose: Intelligent text-based fashion search with goal-oriented results

Key Features:
- Goal-oriented search agent (outfit_planning, price_hunting, style_discovery)
- Natural language query parsing ("blue dress under $100")
- Advanced filtering: colors, price ranges, clothing types
- Auto-correction for common typos
- Exponential backoff for API throttling
- Virtual try-on integration for search results
- Deduplication and presigned URL generation

Search Goals:
- outfit_planning: Complete outfit coordination (20 results)
- price_hunting: Budget-focused searches (12 results, price-sorted)
- style_discovery: Fashion exploration (8 results, relevance-sorted)
"""

import boto3
import json
import os
import logging
import requests
import time
import random
from requests_aws4auth import AWS4Auth
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

INDEX_NAME = os.environ.get('INDEX_NAME', 'fashion-products')
DATASET_BUCKET = os.environ.get('DATASET_BUCKET_NAME') or os.environ.get('DATASET_BUCKET')

s3 = boto3.client('s3')

def exponential_backoff_retry(func, max_retries=3, *args, **kwargs):
    """Execute function with exponential backoff for throttling errors"""
    for attempt in range(max_retries + 1):
        try:
            return func(*args, **kwargs)
        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code in ['ThrottlingException', 'TooManyRequestsException'] and attempt < max_retries:
                wait_time = (2 ** attempt) + random.uniform(0, 1)
                logger.warning(f"Throttling detected. Retrying in {wait_time:.1f}s... (attempt {attempt + 1}/{max_retries})")
                time.sleep(wait_time)
                continue
            else:
                raise
        except requests.exceptions.RequestException as e:
            if hasattr(e, 'response') and e.response and e.response.status_code in [429, 500] and attempt < max_retries:
                error_type = "Rate limited" if e.response.status_code == 429 else "Server error"
                wait_time = (2 ** attempt) + random.uniform(0, 1)
                logger.warning(f"{error_type}. Retrying in {wait_time:.1f}s... (attempt {attempt + 1}/{max_retries})")
                time.sleep(wait_time)
                continue
            else:
                raise
    return None

def generate_presigned_url(bucket, key, expiration=3600):
    """Generate a presigned URL for an S3 object"""
    try:
        if not bucket or not key:
            return None
        response = s3.generate_presigned_url('get_object',
                                             Params={'Bucket': bucket, 'Key': key},
                                             ExpiresIn=expiration)
        return response
    except Exception as e:
        logger.error(f"Error generating presigned URL for {bucket}/{key}: {str(e)}")
        return None

class GoalOrientedFashionAgent:
    def __init__(self):
        self.name = "GoalOrientedFashionAgent"
        self.session_context = {}
        self.goals = {
            'outfit_planning': ['find_base_item', 'find_matching_items', 'check_budget'],
            'price_hunting': ['search_items', 'compare_prices', 'find_alternatives'],
            'style_discovery': ['search_items', 'find_similar', 'suggest_variations']
        }
        
    def identify_goal(self, query: str) -> str:
        """Identify user's goal from query"""
        query_lower = query.lower()
        
        if any(word in query_lower for word in ['outfit', 'complete', 'match', 'coordinate']):
            return 'outfit_planning'
        elif any(word in query_lower for word in ['cheap', 'affordable', 'budget', 'under']):
            return 'price_hunting'
        else:
            return 'style_discovery'
    
    def parse_query(self, query: str) -> dict:
        """Parse user query into structured search parameters"""
        logger.info(f"Parsing query: '{query}'")
        query_lower = query.lower()
        params = {'confidence': 0.0, 'goal': self.identify_goal(query)}
        
        # Clothing type mapping - match what's in your index
        clothing_map = {
            'dress': 'Dress', 'dresses': 'Dress', 'Dress': 'Dress',
            'shirt': 'Tshirts', 'tshirt': 'Tshirts', 't-shirt': 'Tshirts',
            'jeans': 'Jeans', 'jacket': 'Jackets', 'hoodie': 'Hoodies',
            'top': 'Tops', 'pants': 'Trousers', 'trousers': 'Trousers'
        }
        
        for key, value in clothing_map.items():
            if key in query_lower:
                params['article_type'] = value
                params['confidence'] += 0.3
                logger.info(f"Found clothing type: {key} -> {value}")
                break
                
        # Color mapping
        color_map = {
            'blue': 'Blue', 'red': 'Red', 'black': 'Black', 'white': 'White',
            'green': 'Green', 'pink': 'Pink', 'grey': 'Grey', 'gray': 'Grey',
            'brown': 'Brown', 'yellow': 'Yellow', 'purple': 'Purple',
            'beige': 'Beige', 'orange': 'Orange', 'navy': 'Navy'
        }
        for key, value in color_map.items():
            if key in query_lower:
                params['color'] = value
                params['confidence'] += 0.2
                logger.info(f"Found color: {key} -> {value}")
                break
                
        # Enhanced price parsing with debug logging
        import re
        
        logger.info(f"DEBUG: Analyzing query for price patterns: '{query_lower}'")
        
        # Look for specific price patterns like "under $50", "below $30", "less than $100"
        price_pattern = r'(?:under|below|less than|max)\s*\$?(\d+)'
        price_match = re.search(price_pattern, query_lower)
        if price_match:
            params['max_price'] = int(price_match.group(1))
            params['confidence'] += 0.3
            logger.info(f"DEBUG: Found specific max price pattern: ${price_match.group(1)}")
        
        # Look for minimum price patterns like "over $100", "above $50", "more than $75"
        min_price_pattern = r'(?:over|above|more than|min)\s*\$?(\d+)'
        min_price_match = re.search(min_price_pattern, query_lower)
        if min_price_match:
            params['min_price'] = int(min_price_match.group(1))
            params['confidence'] += 0.3
            logger.info(f"DEBUG: Found specific min price pattern: ${min_price_match.group(1)}")
        
        # Look for price range patterns like "between $20 and $50"
        range_pattern = r'between\s*\$?(\d+)\s*(?:and|to|-|–)\s*\$?(\d+)'
        range_match = re.search(range_pattern, query_lower)
        if range_match:
            params['min_price'] = int(range_match.group(1))
            params['max_price'] = int(range_match.group(2))
            params['confidence'] += 0.4
            logger.info(f"DEBUG: Found price range pattern: ${range_match.group(1)} - ${range_match.group(2)}")
        
        # Fallback to keyword-based pricing if no specific amounts found
        elif not price_match and not min_price_match and not range_match:
            if any(word in query_lower for word in ['cheap', 'affordable', 'budget']):
                params['max_price'] = 50
                params['confidence'] += 0.2
                logger.info("DEBUG: Found price keyword: cheap/affordable, max_price=50")
            elif any(word in query_lower for word in ['expensive', 'premium', 'luxury']):
                params['min_price'] = 200
                params['confidence'] += 0.2
                logger.info("DEBUG: Found price keyword: expensive/premium, min_price=200")
            
        logger.info(f"Parsed params: {params}")
        return params
    
    def correct_typos(self, query: str) -> str:
        """Auto-correct common typos"""
        corrections = {
            'tshrit': 'tshirt', 'jens': 'jeans', 'jaket': 'jacket',
            'blak': 'black', 'blu': 'blue'
        }
        
        corrected = query.lower()
        for mistake, correction in corrections.items():
            if mistake in corrected:
                corrected = corrected.replace(mistake, correction)
                logger.info(f"Auto-corrected '{mistake}' to '{correction}'")
                
        return corrected
    
    def build_search_query(self, params: dict, query: str = "") -> dict:
        """Build OpenSearch query optimized for price, type, and color filtering"""
        must_clauses = []
        should_clauses = []
        filter_clauses = []
        
        # Item type as MUST clause (required)
        if params.get('article_type'):
            must_clauses.append({"term": {"article_type": params['article_type']}})
            
        # Color as MUST clause when specified (for precise filtering)
        if params.get('color'):
            must_clauses.append({"term": {"color": params['color']}})
            
        # Price filtering as FILTER clause (efficient and precise)
        if params.get('min_price') or params.get('max_price'):
            price_range = {}
            if params.get('min_price'): 
                price_range['gte'] = params['min_price']
                logger.info(f"Applied min price filter: >= ${params['min_price']}")
            if params.get('max_price'): 
                price_range['lte'] = params['max_price']
                logger.info(f"Applied max price filter: <= ${params['max_price']}")
            filter_clauses.append({"range": {"price": price_range}})
            logger.info(f"Complete price filter applied: {price_range}")
            
        # Enhanced search for when no specific params found
        if not must_clauses and not should_clauses:
            query_terms = query.lower().split()
            color_terms = ['black', 'blue', 'red', 'white', 'green', 'pink', 'grey', 'brown', 'yellow', 'purple']
            item_terms = ['jacket', 'dress', 'shirt', 'jeans', 'pants', 'hoodie', 'sweater']
            
            found_colors = [term for term in query_terms if term in color_terms]
            found_items = [term for term in query_terms if term in item_terms]
            
            if found_items:
                # Item type as MUST
                must_clauses.append({
                    "match": {"article_type": {"query": found_items[0], "boost": 3.0}}
                })
                
            if found_colors:
                # Color as SHOULD
                should_clauses.append({
                    "term": {"color": {"value": found_colors[0].title(), "boost": 1.0}}
                })
            
            # Fallback multi-match with item type heavily boosted
            if not must_clauses:
                must_clauses.append({
                    "multi_match": {
                        "query": query,
                        "fields": ["article_type^3.0", "name^2", "productDisplayName^2", "color^0.5"],
                        "fuzziness": "AUTO"
                    }
                })
                
        # Goal-oriented sorting
        sort_order = [{"_score": {"order": "desc"}}]
        if params.get('goal') == 'price_hunting':
            sort_order = [{"price": {"order": "asc"}}, {"_score": {"order": "desc"}}]
        elif params.get('goal') == 'outfit_planning':
            sort_order = [{"_score": {"order": "desc"}}, {"price": {"order": "asc"}}]
        
        # If no specific criteria found, use broad search
        if not must_clauses and not should_clauses and not filter_clauses:
            must_clauses.append({
                "multi_match": {
                    "query": query,
                    "fields": ["article_type^3", "name^2", "color^1.5", "description"],
                    "fuzziness": "AUTO"
                }
            })
        
        # Ensure we have at least one query clause
        if not must_clauses and not should_clauses:
            must_clauses.append({"match_all": {}})
        
        # Build query without problematic fields first
        bool_query = {
            "must": must_clauses,
            "should": should_clauses
        }
        
        # Add filter clauses if any
        if filter_clauses:
            bool_query["filter"] = filter_clauses
            
        # Add must_not only if we're confident about category field
        # bool_query["must_not"] = [{"terms": {"category": ["Accessories", "Personal Care"]}}]
        
        final_query = {
            "query": {
                "bool": bool_query
            },
            "sort": sort_order,
            "size": 20
        }
        
        # Only add collapse if we're sure the field exists
        # final_query["collapse"] = {"field": "product_id.keyword"}
        
        logger.info(f"DEBUG: Final OpenSearch query: {json.dumps(final_query, indent=2)}")
        return final_query

def opensearch_request_with_retry(url, auth, headers, data):
    """Make OpenSearch request with exponential backoff"""
    def _request():
        response = requests.post(url, auth=auth, headers=headers, data=data)
        if response.status_code in [429, 500]:
            raise requests.exceptions.RequestException(response=response)
        return response
    
    try:
        return exponential_backoff_retry(_request)
    except requests.exceptions.RequestException as e:
        if hasattr(e, 'response') and e.response and e.response.status_code in [429, 500]:
            error_type = "throttled" if e.response.status_code == 429 else "server error"
            logger.error(f"OpenSearch {error_type} after retries")
            return type('MockResponse', (), {'status_code': e.response.status_code, 'throttled': True})()
        else:
            raise

def get_opensearch_client():
    opensearch_endpoint = os.environ.get('OPENSEARCH_ENDPOINT')
    region = os.environ.get('AWS_REGION', 'us-east-1')
    credentials = boto3.Session().get_credentials()
    awsauth = AWS4Auth(credentials.access_key, credentials.secret_key, region, 'aoss', session_token=credentials.token)
    
    return {
        'endpoint': opensearch_endpoint,
        'auth': awsauth,
        'headers': {'Content-Type': 'application/json'}
    }

def lambda_handler(event, context):
    """Lambda handler with CORS support and presigned URLs"""
    logger.info("=== TEXT SEARCH STARTED ===")
    logger.info(f"HTTP method: {event.get('httpMethod')}")
    
    # Handle CORS preflight
    if event.get('httpMethod') == 'OPTIONS':
        return {
            'statusCode': 200,
            'headers': {
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key,X-Amz-Security-Token',
                'Access-Control-Allow-Methods': 'GET,POST,OPTIONS'
            },
            'body': ''
        }
    
    try:
        body = json.loads(event.get('body', '{}'))
        user_query = body.get('query', '')
        logger.info(f"User query: '{user_query}'")
        
        if not user_query:
            return {
                'statusCode': 400,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'Query required'})
            }
        
        agent = GoalOrientedFashionAgent()
        
        # Use local goal-oriented fashion agent
        logger.info("Using goal-oriented fashion agent")
        
        corrected_query = agent.correct_typos(user_query)
        search_params = agent.parse_query(corrected_query)
        
        # Goal-oriented search sizing
        goal = search_params.get('goal', 'style_discovery')
        search_size = 20 if goal == 'outfit_planning' else 12 if goal == 'price_hunting' else 8
        
        search_query = agent.build_search_query(search_params, corrected_query)
        search_query['size'] = search_size
        
        opensearch_client = get_opensearch_client()
        search_url = f"{opensearch_client['endpoint']}/{INDEX_NAME}/_search"
        
        response = opensearch_request_with_retry(
            search_url,
            opensearch_client['auth'],
            opensearch_client['headers'],
            json.dumps(search_query)
        )
        
        # Handle OpenSearch throttling
        if hasattr(response, 'throttled') and response.throttled:
            return {
                'statusCode': 429,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({
                    'error': 'Try again later',
                    'message': 'Search is busy. Please try again in a few moments.',
                    'throttled': True,
                    'retry_after': 3
                })
            }
        
        if response.status_code == 200:
            result = response.json()
            hits = result.get('hits', {}).get('hits', [])
            
            # Format results with presigned URLs and deduplication
            results = []
            seen_ids = set()
            seen_names = set()
            
            logger.info(f"DEBUG: Processing {len(hits)} hits from OpenSearch")
            
            for i, hit in enumerate(hits):
                source = hit['_source']
                product_id = source.get('product_id')
                product_name = source.get('name') or source.get('productDisplayName')
                
                # Create unique key combining multiple fields
                unique_key = f"{product_id}_{product_name}_{source.get('color')}_{source.get('price')}"
                
                logger.info(f"DEBUG: Hit {i}: ID={product_id}, Name={product_name}, Key={unique_key}")
                
                # Skip duplicates based on multiple criteria
                if product_id in seen_ids or product_name in seen_names or unique_key in seen_ids:
                    logger.info(f"DEBUG: Skipping duplicate - ID: {product_id}, Name: {product_name}")
                    continue
                    
                seen_ids.add(product_id)
                seen_ids.add(unique_key)
                seen_names.add(product_name)
                
                image_key = source.get('image_url')
                image_url = generate_presigned_url(DATASET_BUCKET, image_key) if image_key else None
                
                # Add virtual try-on capability
                virtual_tryon_enabled = bool(image_key)
                
                results.append({
                    'id': product_id,
                    'name': product_name,
                    'type': source.get('article_type'),
                    'color': source.get('color'),
                    'price': source.get('price', 0),
                    'image_url': image_url,
                    'virtual_tryon': {
                        'enabled': virtual_tryon_enabled,
                        'dataset_key': image_key if virtual_tryon_enabled else None
                    }
                })
                
            logger.info(f"DEBUG: Final results count: {len(results)} (from {len(hits)} hits)")
            
            confidence = search_params.get('confidence', 0.0)
            goal = search_params.get('goal', 'style_discovery')
            goal_messages = {
                'outfit_planning': f"Found {len(results)} items for your outfit",
                'price_hunting': f"Found {len(results)} budget-friendly options",
                'style_discovery': f"Found {len(results)} style options"
            }
            message = goal_messages.get(goal, f"Found {len(results)} items")
            
            return {
                'statusCode': 200,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({
                    'message': message,
                    'search_results': results,
                    'confidence': confidence,
                    'total_results': len(results),
                    'goal': goal,
                    'agent_framework': 'Goal-Oriented Fashion Agent'
                })
            }
        elif response.status_code in [429, 500]:
            return {
                'statusCode': response.status_code,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({
                    'error': 'Try again later',
                    'message': 'Service is busy. Please try again in a few moments.',
                    'throttled': True,
                    'retry_after': 5
                })
            }
        else:
            # Log detailed error for debugging
            error_details = f"OpenSearch error {response.status_code}"
            try:
                error_body = response.json()
                logger.error(f"OpenSearch error details: {json.dumps(error_body, indent=2)}")
                error_details = f"OpenSearch error: {error_body.get('error', {}).get('reason', 'Unknown error')}"
            except:
                logger.error(f"OpenSearch error {response.status_code}: {response.text}")
                error_details = f"OpenSearch error {response.status_code}: {response.text[:200]}"
            
            logger.error(f"Search failed: {response.status_code}")
            return {
                'statusCode': 500,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'Search failed', 'details': error_details})
            }
        
    except Exception as e:
        logger.error(f"Error in text search: {str(e)}")
        return {
            'statusCode': 500,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': str(e)})
        }
