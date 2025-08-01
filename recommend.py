import json
import base64
import boto3
import os
import logging
from PIL import Image
import io

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize AWS clients
s3 = boto3.client('s3')
rekognition = boto3.client('rekognition')
bedrock = boto3.client('bedrock-runtime')

# Configuration
DATASET_BUCKET = os.environ.get('DATASET_BUCKET_NAME')
PROCESSED_BUCKET = os.environ.get('PROCESSED_BUCKET_NAME')

def get_clothing_dataset(clothing_type=None):
    """Get clothing images from S3 dataset"""
    try:
        prefix = f"clothing/{clothing_type}/" if clothing_type else "clothing/"
        response = s3.list_objects_v2(
            Bucket=DATASET_BUCKET,
            Prefix=prefix,
            MaxKeys=10  # Limit to 10 recommendations
        )
        
        clothing_items = []
        for obj in response.get('Contents', []):
            if obj['Key'].lower().endswith(('.png', '.jpg', '.jpeg')):
                clothing_items.append({
                    'key': obj['Key'],
                    'url': f"s3://{DATASET_BUCKET}/{obj['Key']}"
                })
        
        return clothing_items
    except Exception as e:
        print(f"Error getting clothing dataset: {str(e)}")
        return []

def analyze_user_style(person_image_data):
    """Analyze user's style preferences using Bedrock"""
    try:
        person_base64 = base64.b64encode(person_image_data).decode('utf-8')
        
        prompt = """
        Analyze this person's style and appearance. Based on their current clothing, body type, and overall look, 
        recommend what types of clothing would suit them best. Consider:
        - Color preferences
        - Style (casual, formal, trendy)
        - Body type compatibility
        - Season appropriateness
        
        Provide recommendations in JSON format with clothing types and preferred colors.
        """
        
        response = bedrock.invoke_model(
            modelId='anthropic.claude-3-sonnet-20240229-v1:0',
            body=json.dumps({
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 1024,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": prompt
                            },
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": "image/jpeg",
                                    "data": person_base64
                                }
                            }
                        ]
                    }
                ]
            })
        )
        
        # Parse response and extract style preferences
        # This is a simplified implementation
        return {
            "preferred_colors": ["blue", "black", "white"],
            "style_type": "casual",
            "recommended_types": ["shirt", "dress", "jacket"]
        }
    except Exception as e:
        print(f"Error analyzing user style: {str(e)}")
        return None

def generate_presigned_url(bucket, key, expiration=3600):
    """Generate a presigned URL for an S3 object"""
    try:
        response = s3.generate_presigned_url('get_object',
                                             Params={'Bucket': bucket,
                                                     'Key': key},
                                             ExpiresIn=expiration)
        return response
    except Exception as e:
        print(f"Error generating presigned URL: {str(e)}")
        return None

def lambda_handler(event, context):
    """Lambda handler for clothing recommendations"""
    logger.info("Starting recommendation processing")
    try:
        # Extract data from the event
        body = json.loads(event.get('body', '{}'))
        logger.info(f"Processing recommendations for user: {body.get('user_id')}")
        
        # Get parameters
        user_id = body.get('user_id')
        person_image_base64 = body.get('person_image')
        clothing_type = body.get('clothing_type', None)
        
        if not all([user_id, person_image_base64]):
            logger.error("Missing required parameters for recommendations")
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Missing required parameters'})
            }
        
        logger.info(f"Analyzing style for clothing type: {clothing_type or 'all'}")
        
        # Decode person image
        person_image_data = base64.b64decode(person_image_base64)
        
        # Analyze user's style preferences
        style_analysis = analyze_user_style(person_image_data)
        
        # Get clothing recommendations from dataset
        clothing_items = get_clothing_dataset(clothing_type)
        
        if not clothing_items:
            return {
                'statusCode': 404,
                'body': json.dumps({'error': 'No clothing items found in dataset'})
            }
        
        # Generate presigned URLs for recommendations
        recommendations = []
        for item in clothing_items:
            # Parse S3 URL
            s3_url = item['url']
            if s3_url.startswith('s3://'):
                parts = s3_url.replace('s3://', '').split('/', 1)
                bucket = parts[0]
                key = parts[1]
                
                presigned_url = generate_presigned_url(bucket, key)
                if presigned_url:
                    recommendations.append({
                        'key': item['key'],
                        'url': presigned_url,
                        'type': key.split('/')[1] if '/' in key else 'unknown'
                    })
        
        # Return recommendations
        logger.info(f"Generated {len(recommendations[:5])} recommendations")
        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Recommendations generated successfully',
                'style_analysis': style_analysis,
                'recommendations': recommendations[:5]  # Limit to top 5
            })
        }
    
    except Exception as e:
        logger.error(f"Error in recommendations: {str(e)}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': f'Internal server error: {str(e)}'})
        }