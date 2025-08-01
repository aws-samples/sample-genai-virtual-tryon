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
BUCKET_NAME = os.environ.get('UPLOAD_BUCKET_NAME')
PROCESSED_BUCKET = os.environ.get('PROCESSED_BUCKET_NAME')

def validate_image(image_data):
    """Validate if the image is PNG or JPEG and return the image format"""
    try:
        img = Image.open(io.BytesIO(image_data))
        if img.format not in ['PNG', 'JPEG']:
            return False, None
        return True, img.format.lower()
    except Exception:
        return False, None

def detect_person(image_data):
    """Detect person in the image using Amazon Rekognition"""
    try:
        response = rekognition.detect_labels(
            Image={'Bytes': image_data},
            MaxLabels=10,
            MinConfidence=80
        )
        
        # Check if person is detected
        for label in response['Labels']:
            if label['Name'] == 'Person':
                return True, response
        
        return False, response
    except Exception as e:
        print(f"Error detecting person: {str(e)}")
        return False, None

def apply_virtual_clothing(person_image_data, clothing_image_data, clothing_type):
    """Apply virtual clothing using Bedrock generative AI model"""
    try:
        # Convert clothing image to base64
        clothing_base64 = base64.b64encode(clothing_image_data).decode('utf-8')
        person_base64 = base64.b64encode(person_image_data).decode('utf-8')
        
        prompt = f"""
        Apply the clothing item from the second image onto the person in the first image.
        This is a virtual try-on for {clothing_type}.
        Make the result look natural and realistic, as if the person is actually wearing the clothing item.
        Maintain the person's pose and proportions while fitting the clothing to their body.
        """
        
        response = bedrock.invoke_model(
            modelId='anthropic.claude-3-sonnet-20240229-v1:0',  # Example model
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
                            },
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": "image/jpeg",
                                    "data": clothing_base64
                                }
                            }
                        ]
                    }
                ]
            })
        )
        
        # In a real implementation, you would process the response to get the modified image
        # This is a placeholder for the actual implementation
        # For now, we'll just return the person image as a placeholder
        return person_image_data
    except Exception as e:
        print(f"Error applying virtual clothing: {str(e)}")
        return None

def save_image(image_data, user_id, image_type, format_type):
    """Save the image to S3 and return the URL"""
    try:
        key = f"{user_id}/{image_type}.{format_type}"
        logger.info(f"Saving image to bucket: {BUCKET_NAME}, key: {key}")
        
        if not BUCKET_NAME:
            logger.error("UPLOAD_BUCKET_NAME environment variable not set")
            return None
            
        s3.put_object(
            Bucket=BUCKET_NAME,
            Key=key,
            Body=image_data,
            ContentType=f"image/{format_type}"
        )
        logger.info(f"Successfully saved image: {key}")
        return f"s3://{BUCKET_NAME}/{key}"
    except Exception as e:
        logger.error(f"Error saving image: {str(e)}")
        return None

def save_processed_image(image_data, user_id, clothing_type, format_type):
    """Save the processed image to S3 and return the URL"""
    try:
        key = f"{user_id}/{clothing_type}_result.{format_type}"
        logger.info(f"Saving processed image to bucket: {PROCESSED_BUCKET}, key: {key}")
        
        if not PROCESSED_BUCKET:
            logger.error("PROCESSED_BUCKET_NAME environment variable not set")
            return None
            
        s3.put_object(
            Bucket=PROCESSED_BUCKET,
            Key=key,
            Body=image_data,
            ContentType=f"image/{format_type}"
        )
        logger.info(f"Successfully saved processed image: {key}")
        return f"s3://{PROCESSED_BUCKET}/{key}"
    except Exception as e:
        logger.error(f"Error saving processed image: {str(e)}")
        return None

def lambda_handler(event, context):
    """Main Lambda handler function"""
    logger.info("Starting virtual try-on processing")
    try:
        # Extract data from the event
        body = json.loads(event.get('body', '{}'))
        logger.info(f"Processing request for user: {body.get('user_id')}")
        
        # Get parameters
        user_id = body.get('user_id')
        clothing_type = body.get('clothing_type')
        person_image_base64 = body.get('person_image')
        clothing_image_base64 = body.get('clothing_image')
        
        # Validate required parameters
        if not all([user_id, clothing_type, person_image_base64, clothing_image_base64]):
            logger.error("Missing required parameters")
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Missing required parameters'})
            }
        
        logger.info(f"Processing {clothing_type} for user {user_id}")
        logger.info(f"Environment variables - Upload bucket: {BUCKET_NAME}, Processed bucket: {PROCESSED_BUCKET}")
        
        # Decode images
        person_image_data = base64.b64decode(person_image_base64)
        clothing_image_data = base64.b64decode(clothing_image_base64)
        logger.info(f"Decoded images - Person: {len(person_image_data)} bytes, Clothing: {len(clothing_image_data)} bytes")
        
        # Validate person image format
        valid_person, person_format = validate_image(person_image_data)
        if not valid_person:
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Invalid person image format. Only PNG and JPEG are supported.'})
            }
        
        # Validate clothing image format
        valid_clothing, clothing_format = validate_image(clothing_image_data)
        if not valid_clothing:
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Invalid clothing image format. Only PNG and JPEG are supported.'})
            }
        
        # Save original images
        person_url = save_image(person_image_data, user_id, "person", person_format)
        clothing_url = save_image(clothing_image_data, user_id, "clothing", clothing_format)
        
        if not person_url or not clothing_url:
            return {
                'statusCode': 500,
                'body': json.dumps({'error': 'Failed to save the images'})
            }
        
        # Detect person in the image
        person_detected, _ = detect_person(person_image_data)
        if not person_detected:
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'No person detected in the image'})
            }
        
        # Apply virtual clothing
        processed_image = apply_virtual_clothing(person_image_data, clothing_image_data, clothing_type)
        if not processed_image:
            return {
                'statusCode': 500,
                'body': json.dumps({'error': 'Failed to apply virtual clothing'})
            }
        
        # Save processed image
        processed_url = save_processed_image(processed_image, user_id, clothing_type, person_format)
        if not processed_url:
            return {
                'statusCode': 500,
                'body': json.dumps({'error': 'Failed to save the processed image'})
            }
        
        # Return success response
        logger.info("Virtual try-on completed successfully")
        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Virtual try-on completed successfully',
                'person_image_url': person_url,
                'clothing_image_url': clothing_url,
                'processed_image_url': processed_url
            })
        }
    
    except Exception as e:
        logger.error(f"Error in virtual try-on: {str(e)}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': f'Internal server error: {str(e)}'})
        }