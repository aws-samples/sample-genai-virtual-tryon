#!/usr/bin/env python3
"""
Combined Search + Virtual Try-On API
Single endpoint that handles both text search and virtual try-on requests
"""

import json
import boto3
import os
import logging
from typing import Dict, List, Optional

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Import existing functions
from text_based_search import GoalOrientedFashionAgent, search_opensearch, generate_presigned_url
from virtual_tryon_lambda import lambda_handler as tryon_handler

class CombinedFashionAPI:
    def __init__(self):
        self.search_agent = GoalOrientedFashionAgent()
        self.lambda_client = boto3.client('lambda')
        
    def search_with_tryon_links(self, query: str, user_context: Dict = None) -> Dict:
        """Search for items and include virtual try-on capabilities"""
        try:
            # Process search query
            corrected_query = self.search_agent.correct_typos(query)
            params = self.search_agent.parse_query(corrected_query)
            search_query = self.search_agent.build_search_query(params, corrected_query)
            
            # Execute search
            search_results = search_opensearch(search_query, os.environ.get('INDEX_NAME', 'fashion-products'))
            hits = search_results.get('hits', {}).get('hits', [])
            
            # Process results with try-on integration
            items = []
            for hit in hits:
                source = hit['_source']
                
                # Generate presigned URL for viewing
                image_url = None
                dataset_bucket = os.environ.get('DATASET_BUCKET_NAME')
                if source.get('image_path') and dataset_bucket:
                    image_url = generate_presigned_url(dataset_bucket, source['image_path'])
                
                # Create enhanced item with try-on capability
                item = {
                    'id': hit['_id'],
                    'score': hit['_score'],
                    'product_name': source.get('product_name', ''),
                    'price': source.get('price'),
                    'color': source.get('color', ''),
                    'article_type': source.get('article_type', ''),
                    'description': source.get('description', ''),
                    'image_path': source.get('image_path', ''),
                    'image_url': image_url,
                    
                    # Virtual try-on integration
                    'virtual_tryon': {
                        'available': bool(source.get('image_path')),
                        'dataset_key': source.get('image_path'),
                        'endpoint': '/api/virtual-tryon',
                        'required_fields': ['person_image', 'clothing_dataset_key']
                    }
                }
                items.append(item)
            
            return {
                'success': True,
                'query': query,
                'corrected_query': corrected_query if corrected_query != query else None,
                'search_params': params,
                'total_results': len(items),
                'items': items,
                'tryon_enabled_count': sum(1 for item in items if item['virtual_tryon']['available'])
            }
            
        except Exception as e:
            logger.error(f"Search error: {str(e)}")
            return {
                'success': False,
                'error': f'Search failed: {str(e)}'
            }
    
    def quick_tryon_from_search(self, query: str, person_image_base64: str, item_index: int = 0) -> Dict:
        """Search and immediately try on the first/specified result"""
        try:
            # Search for items
            search_result = self.search_with_tryon_links(query)
            
            if not search_result['success']:
                return search_result
            
            items = search_result['items']
            if not items:
                return {'success': False, 'error': 'No items found for query'}
            
            if item_index >= len(items):
                return {'success': False, 'error': f'Item index {item_index} out of range (0-{len(items)-1})'}
            
            selected_item = items[item_index]
            
            if not selected_item['virtual_tryon']['available']:
                return {'success': False, 'error': 'Selected item cannot be tried on'}
            
            # Perform virtual try-on
            tryon_event = {
                'body': json.dumps({
                    'person_image': person_image_base64,
                    'clothing_dataset_key': selected_item['virtual_tryon']['dataset_key'],
                    'user_id': 'search_tryon_user'
                })
            }
            
            tryon_result = tryon_handler(tryon_event, {})
            tryon_body = json.loads(tryon_result.get('body', '{}'))
            
            return {
                'success': tryon_result.get('statusCode') == 200,
                'search_query': query,
                'selected_item': selected_item,
                'tryon_result': tryon_body,
                'total_items_found': len(items)
            }
            
        except Exception as e:
            logger.error(f"Quick try-on error: {str(e)}")
            return {
                'success': False,
                'error': f'Quick try-on failed: {str(e)}'
            }

def lambda_handler(event, context):
    """Main Lambda handler for combined search + try-on API"""
    try:
        # Parse request
        http_method = event.get('httpMethod', 'POST')
        path = event.get('path', '')
        body = json.loads(event.get('body', '{}'))
        
        api = CombinedFashionAPI()
        
        # Route requests based on path
        if path.endswith('/search') or (not path and body.get('action') == 'search'):
            # Text search with try-on links
            query = body.get('query', '').strip()
            if not query:
                return create_response(400, {'error': 'Query parameter is required'})
            
            result = api.search_with_tryon_links(query, body.get('user_context'))
            status_code = 200 if result['success'] else 400
            return create_response(status_code, result)
        
        elif path.endswith('/virtual-tryon') or (not path and body.get('action') == 'virtual_tryon'):
            # Direct virtual try-on
            return tryon_handler(event, context)
        
        elif path.endswith('/search-and-tryon') or (not path and body.get('action') == 'search_and_tryon'):
            # Combined search + immediate try-on
            query = body.get('query', '').strip()
            person_image = body.get('person_image')
            item_index = body.get('item_index', 0)
            
            if not query or not person_image:
                return create_response(400, {'error': 'Query and person_image are required'})
            
            result = api.quick_tryon_from_search(query, person_image, item_index)
            status_code = 200 if result['success'] else 400
            return create_response(status_code, result)
        
        else:
            # Default: return API documentation
            return create_response(200, {
                'api_name': 'Combined Fashion Search + Virtual Try-On API',
                'endpoints': {
                    '/search': {
                        'method': 'POST',
                        'description': 'Search for fashion items with virtual try-on links',
                        'required_fields': ['query'],
                        'optional_fields': ['user_context']
                    },
                    '/virtual-tryon': {
                        'method': 'POST', 
                        'description': 'Perform virtual try-on with specific item',
                        'required_fields': ['person_image', 'clothing_dataset_key'],
                        'optional_fields': ['user_id']
                    },
                    '/search-and-tryon': {
                        'method': 'POST',
                        'description': 'Search and immediately try on first result',
                        'required_fields': ['query', 'person_image'],
                        'optional_fields': ['item_index']
                    }
                },
                'example_usage': {
                    'search': {
                        'query': 'blue dress under $100'
                    },
                    'search_and_tryon': {
                        'query': 'red jacket',
                        'person_image': 'base64_encoded_image',
                        'item_index': 0
                    }
                }
            })
        
    except Exception as e:
        logger.error(f"API error: {str(e)}")
        return create_response(500, {'error': f'Internal server error: {str(e)}'})

def create_response(status_code: int, body: Dict) -> Dict:
    """Create standardized API response"""
    return {
        'statusCode': status_code,
        'headers': {
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Headers': 'Content-Type',
            'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
            'Content-Type': 'application/json'
        },
        'body': json.dumps(body)
    }

# Example usage and testing
if __name__ == "__main__":
    # Test search functionality
    test_search_event = {
        'httpMethod': 'POST',
        'path': '/search',
        'body': json.dumps({
            'query': 'blue dress under $100'
        })
    }
    
    print("Testing search endpoint:")
    result = lambda_handler(test_search_event, {})
    print(json.dumps(json.loads(result['body']), indent=2))
    
    # Test API documentation
    test_docs_event = {
        'httpMethod': 'GET',
        'path': '/',
        'body': '{}'
    }
    
    print("\nTesting API documentation:")
    result = lambda_handler(test_docs_event, {})
    print(json.dumps(json.loads(result['body']), indent=2))