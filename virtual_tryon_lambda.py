"""
Virtual Try-On Lambda Function
=============================

Purpose: Core AI-powered virtual clothing try-on processing using Amazon Nova Canvas

Key Features:
- Processes person + clothing images for virtual try-on
- Supports both user uploads and dataset items  
- Automatic garment type detection (UPPER_BODY, LOWER_BODY, FULL_BODY, FOOTWEAR)
- Enhanced gender detection (filename parsing + article type inference)
- Image normalization and validation
- DynamoDB analytics tracking with complete gender coverage
- AWS Rekognition integration for person detection

Input: Person image + clothing image (base64 or dataset key)
Output: Processed virtual try-on image with presigned URL
AI Models: Amazon Nova Canvas (try-on), AWS Rekognition (detection)
"""

import boto3
import json
import base64
import os
import datetime
import uuid
import io
from PIL import Image
import time

bedrock = boto3.client("bedrock-runtime")
s3 = boto3.client("s3")
rekognition = boto3.client("rekognition")
dynamodb = boto3.resource('dynamodb')

upload_bucket  = os.environ.get("UPLOAD_BUCKET_NAME")
output_bucket  = os.environ.get("PROCESSED_BUCKET_NAME")
dataset_bucket = os.environ.get("DATASET_BUCKET_NAME")  
analytics_table = os.environ.get('USER_ANALYTICS_TABLE')


def get_base64_from_s3(key, bucket):
    response = s3.get_object(Bucket=bucket, Key=key)
    image_content = response['Body'].read()
    image_base64 = base64.b64encode(image_content).decode('utf-8')
    return image_base64

def save_base64_image_to_s3(base64_image, key, bucket):
    image_bytes = base64.b64decode(base64_image)
    content_type = "image/jpeg"
    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=image_bytes,
        ContentType=content_type
    )

def generate_presigned_url(bucket, key, expiration=3600):
    try:
        print(f"Generating presigned URL for bucket: {bucket}, key: {key}")
        
        # Check if object exists and get its metadata
        try:
            head_response = s3.head_object(Bucket=bucket, Key=key)
            print(f"Object exists: {bucket}/{key}")
            print(f"Object metadata: {head_response.get('Metadata', {})}")
            print(f"Server side encryption: {head_response.get('ServerSideEncryption', 'None')}")
        except Exception as head_error:
            print(f"Object does not exist or access denied: {head_error}")
            return None
        
        # For KMS-encrypted objects, include all necessary parameters
        params = {
            'Bucket': bucket, 
            'Key': key,
            'ResponseContentType': 'image/jpeg',
            'ResponseContentDisposition': 'inline'
        }
        
        # Add KMS parameters if the object is KMS encrypted
        if head_response.get('ServerSideEncryption') == 'aws:kms':
            print("Object is KMS encrypted, adding SSE parameters")
            kms_key_id = head_response.get('SSEKMSKeyId')
            if kms_key_id:
                print(f"Using KMS Key ID: {kms_key_id}")
        
        print(f"Generating presigned URL with params: {params}")
        
        url = s3.generate_presigned_url('get_object',
                                       Params=params,
                                       ExpiresIn=expiration)
        print(f"Successfully generated presigned URL (length: {len(url)})")
        return url
        
    except Exception as e:
        print(f"Error generating presigned URL: {str(e)}")
        print(f"Error type: {type(e).__name__}")
        import traceback
        print(f"Full traceback: {traceback.format_exc()}")
        return None

def detect_garment_type(image_key, bucket):
    # Get the image from S3
    response = s3.get_object(Bucket=bucket, Key=image_key)
    image_bytes = response['Body'].read()
    
    # Detect labels using Rekognition
    rekognition_response = rekognition.detect_labels(
        Image={'Bytes': image_bytes},
        MaxLabels=20,
        MinConfidence=70
    )

    # Define keywords for each garment type
    footwear_keywords = ['shoe', 'shoes', 'boot', 'boots', 'footwear', 'sneaker', 'sandal', 'heels', 'heel']
    upper_body_keywords = [
        'shirt','sweater','blouse','top','hoodie','t-shirt','tee',
        'jacket','coat','trenchcoat','blazer','cardigan','pullover','sweatshirt'
    ]
    lower_body_keywords = [
        'pants','jeans','shorts','trouser','trousers','leggings','skirt','chinos'
    ]
    full_body_keywords = [
        'dress','gown','jumpsuit','overall','robe'
    ]


    # Check for matches in detected labels
    labels = [label['Name'].lower() for label in rekognition_response['Labels']]
    
    if any(keyword in labels for keyword in full_body_keywords):
        return "FULL_BODY"
    elif any(keyword in labels for keyword in footwear_keywords):
        return "FOOTWEAR"
    elif any(keyword in labels for keyword in lower_body_keywords):
        return "LOWER_BODY"
    elif any(keyword in labels for keyword in upper_body_keywords):
        return "UPPER_BODY"
    else:
        return "FULL_BODY"  # Default to FULL_BODY if no specific match


def detect_article_type(image_key, bucket):
    """Return a specific article_type name matching your index (e.g., 'Jackets', 'Jeans', 'Tshirts')."""
    resp = s3.get_object(Bucket=bucket, Key=image_key)
    img_bytes = resp['Body'].read()
    rek = rekognition.detect_labels(Image={'Bytes': img_bytes}, MaxLabels=25, MinConfidence=65)
    labels = [l['Name'].lower() for l in rek['Labels']]
    # Map Rekognition-y words -> index article_type (must match what you index!)
    ARTICLE_MAP = [
        ('Jackets',   ['jacket','coat','blazer','trench coat','parka','anorak','outerwear']),
        ('Hoodies',   ['hoodie','hooded sweatshirt']),
        ('Sweaters',  ['sweater','jumper','cardigan','pullover','knitwear']),
        ('Shirts',   ['t-shirt','tee','jersey top','crew neck','graphic tee','shirt','dress shirt','button-down','collared shirt','blouse']),
        ('Jeans',     ['jeans','denim pants','denim']),
        ('Trousers',  ['trousers','pants','chinos','slacks','sweatpants','joggers','track pants']),
        ('Shorts',    ['shorts','bermuda shorts']),
        ('Skirts',    ['skirt']),
        ('Leggings',  ['leggings','tights','yoga pants']),
        ('Dress',     ['dress','gown','sundress','evening dress']),
        ('Sneakers',  ['sneaker','trainer','running shoe','athletic shoe']),
        ('Boots',     ['boot','ankle boot','chelsea boot']),
        ('Heels',     ['heel','stiletto','pump']),
        ('Flats',     ['flat','loafer','ballet flat','oxford','derby','moccasin']),
    ]
    for artype, synonyms in ARTICLE_MAP:
        if any(s in labels for s in synonyms):
            return artype
    return None


def extract_clothing_filename(body, clothing_dataset_key, reference_image_key, garment_class=None, article_type=None):
    """Extract or generate clothing filename with priority order"""
    # Priority 1: Dataset filename
    if clothing_dataset_key:
        filename = os.path.basename(clothing_dataset_key)
        print(f"Using dataset filename: {filename}")
        return filename
    
    # Priority 2: Generate intuitive filename for uploads
    if reference_image_key:
        # Extract timestamp from the generated key for uniqueness
        base_filename = os.path.basename(reference_image_key)
        timestamp_part = base_filename.split('-')[0] if '-' in base_filename else "upload"
        
        # Create descriptive filename based on detected garment info
        if article_type:
            # Use specific article type (e.g., "uploaded_dress_20250922.jpg")
            category = article_type.lower()
        elif garment_class:
            # Use general garment class (e.g., "uploaded_upper_body_20250922.jpg") 
            category = garment_class.lower().replace('_', '')
        else:
            # Fallback to generic
            category = "clothing"
        
        intuitive_filename = f"uploaded_{category}_{timestamp_part}.jpg"
        print(f"Generated intuitive filename: {intuitive_filename}")
        return intuitive_filename
    
    # Fallback
    filename = os.path.basename(reference_image_key) if reference_image_key else "unknown_upload.jpg"
    print(f"Using fallback filename: {filename}")
    return filename

def get_clothing_gender_from_dataset(clothing_dataset_key):
    """Retrieve gender classification for dataset clothing items using word boundaries"""
    if not clothing_dataset_key:
        return None
        
    try:
        import re
        
        filename = os.path.basename(clothing_dataset_key)
        name_lower = filename.lower().replace("_", " ").replace("-", " ")
        
        # Enhanced patterns with word boundaries to avoid partial matches
        women_pattern = r'\b(women|womens|woman|female|girl|girls|ladies|lady)\b'
        men_pattern = r'\b(men|mens|man|male|mens|boy|boys)\b'
        
        # Check women's keywords first (more specific)
        if re.search(women_pattern, name_lower):
            gender = 'Women'
        elif re.search(men_pattern, name_lower):
            gender = 'Men'
        else:
            gender = 'Unisex'
            
        print(f"Inferred clothing gender: {gender} from filename: {filename} (parsed: '{name_lower}')")
        return gender
        
    except Exception as e:
        print(f"Failed to infer clothing gender (non-blocking): {e}")
        return None

def infer_gender_from_article_type(article_type):
    """Infer gender from article type for user uploads"""
    if not article_type:
        return 'Unisex'
    
    article_lower = article_type.lower()
    
    # Traditionally women's clothing
    if article_lower in ['dress', 'dresses', 'skirt', 'skirts', 'blouse', 'blouses']:
        return 'Women'
    
    # Everything else defaults to Unisex (could be worn by anyone)
    return 'Unisex'

def normalize_base64_image(b64_str, min_w=512, max_w=4096, max_h=4096, jpeg_quality=90):
    """Ensure image width is within [min_w, max_w] (and height <= max_h), convert to JPEG, return base64."""
    raw = base64.b64decode(b64_str)
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    w, h = img.size
    # Scale by width first
    if w < min_w:
        scale = float(min_w) / float(w)
        w, h = int(round(w * scale)), int(round(h * scale))
        img = img.resize((w, h), Image.LANCZOS)
    elif w > max_w:
        scale = float(max_w) / float(w)
        w, h = int(round(w * scale)), int(round(h * scale))
        img = img.resize((w, h), Image.LANCZOS)
    # Clamp height if needed
    if h > max_h:
        scale = float(max_h) / float(h)
        w, h = int(round(w * scale)), max_h
        img = img.resize((w, h), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=jpeg_quality)
    out.seek(0)
    return base64.b64encode(out.getvalue()).decode("utf-8")

def track_user_activity(user_id, activity_data):
    """Track user try-on activity for analytics with enhanced insights"""
    if not analytics_table:
        return
    
    try:
        from datetime import datetime
        
        table = dynamodb.Table(analytics_table)
        # Use numeric timestamp for DynamoDB sort key compatibility
        import time
        timestamp = int(time.time())  # Correct Unix times date issue
        timestamp_readable = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        print(f"Recording analytics at timestamp: {timestamp} ({timestamp_readable})")
        
        # Build analytics item with optimized field order for DynamoDB readability
        analytics_item = {
            # PRIMARY KEYS (Always first)
            'user_id': user_id,
            'timestamp': timestamp,
            
            # HUMAN-READABLE INFO (Most important for viewing)
            'timestamp_readable': timestamp_readable,
            'session_id': activity_data.get('session_id'),
            'clothing_filename': activity_data.get('clothing_filename'),
            
            # CLOTHING DETAILS (Core analytics data)
            'garment_category': activity_data.get('garment_type'),
            'article_type': activity_data.get('article_type'),
            'clothing_gender_category': activity_data.get('clothing_gender'),
            'clothing_source': activity_data.get('clothing_source'),
            
            # TECHNICAL DATA (Supporting info)
            'clothing_s3_path': activity_data.get('clothing_s3_key'),
            
            # SYSTEM METADATA (Auto-cleanup after 1 year)
            'ttl': int(datetime.now().timestamp()) + (365 * 24 * 60 * 60)
        }
        
        # Remove None values to keep DynamoDB clean
        analytics_item = {k: v for k, v in analytics_item.items() if v is not None}
        
        table.put_item(Item=analytics_item)
        print(f"Enhanced analytics tracked for user {user_id}: {len(analytics_item)} fields")
        
    except Exception as e:
        print(f"Failed to track enhanced activity: {e}")



def lambda_handler(event, context):
    print("=== VIRTUAL TRY-ON FUNCTION CALLED ===")
    print(f"Event keys: {list(event.keys())}")
    print(f"Context: {context}")
    print(f"Raw event body: {event.get('body', 'No body')}")
    
    try:
        # Parse the incoming request body
        raw_body = event.get('body', '{}')
        print(f"Raw body type: {type(raw_body)}, length: {len(str(raw_body))}")
        
        body = json.loads(raw_body)
        print(f"Parsed body keys: {list(body.keys()) if isinstance(body, dict) else 'Not a dict'}")
        
        # Get images from request
        person_image         = body.get('person_image')
        clothing_image       = body.get('clothing_image')       # base64 path (old)
        clothing_dataset_key = body.get('clothing_dataset_key') # NEW: s3 key from dataset
        if not person_image or (not clothing_image and not clothing_dataset_key):
            return {
                "statusCode": 400,
                "headers": {"Access-Control-Allow-Origin": "*"},
                "body": json.dumps({"error": "Missing required images"})
            }

        # Save incoming images to S3 first
        timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        unique_id = str(uuid.uuid4())[:8]
        # Save person image
        user_image_key = f"uploads/person/{timestamp}-{unique_id}.jpg"
        save_base64_image_to_s3(person_image, user_image_key, upload_bucket)
        user_image_base64 = get_base64_from_s3(user_image_key, upload_bucket)
        user_image_base64 = normalize_base64_image(user_image_base64)         # <-- normalize
        # (optional) overwrite S3 with normalized bytes for consistency in logs/rekognition
        save_base64_image_to_s3(user_image_base64, user_image_key, upload_bucket)
        
        session_id = f"{timestamp}-{unique_id}"
        user_id = body.get('user_id', 'anonymous')

        # Determine clothing reference image source
        if clothing_dataset_key:
            if not dataset_bucket:
                return {
                    "statusCode": 500,
                    "headers": {"Access-Control-Allow-Origin": "*"},
                    "body": json.dumps({"error": "DATASET_BUCKET_NAME not configured"})
                }
            raw_b64 = get_base64_from_s3(clothing_dataset_key, dataset_bucket)
            reference_image_base64 = normalize_base64_image(raw_b64)          # <-- normalize
            reference_image_key = f"uploads/clothing/{timestamp}-{unique_id}.jpg"
            save_base64_image_to_s3(reference_image_base64, reference_image_key, upload_bucket)
        else:
            reference_image_key = f"uploads/clothing/{timestamp}-{unique_id}.jpg"
            # Save what the browser sent, then read-back & normalize to enforce dims
            save_base64_image_to_s3(clothing_image, reference_image_key, upload_bucket)
            raw_b64 = get_base64_from_s3(reference_image_key, upload_bucket)
            reference_image_base64 = normalize_base64_image(raw_b64)          # <-- normalize
            save_base64_image_to_s3(reference_image_base64, reference_image_key, upload_bucket)

        # Detect garment type first
        garment_class = detect_garment_type(reference_image_key, upload_bucket)

        # detect specific article type to keep recommendations in-family
        article_type_hint = detect_article_type(reference_image_key, upload_bucket)
        print(f"Detected article_type_hint: {article_type_hint}")
        print(f"Detected garment type: {garment_class}")

        # NEW: Extract clothing filename and gender for analytics (after detection)
        clothing_filename = extract_clothing_filename(body, clothing_dataset_key, reference_image_key, garment_class, article_type_hint)
        
        # Enhanced gender detection: dataset items use filename, uploads use article type
        if clothing_dataset_key:
            clothing_gender = get_clothing_gender_from_dataset(clothing_dataset_key)
        else:
            # For user uploads, infer gender from article type
            clothing_gender = infer_gender_from_article_type(article_type_hint)
            print(f"Inferred gender from article type '{article_type_hint}': {clothing_gender}")
        
        print(f"Clothing filename: {clothing_filename}")
        print(f"Clothing gender: {clothing_gender}")
        
        track_user_activity(user_id, {
            'garment_type': garment_class,
            'article_type': article_type_hint,
            'clothing_source': 'dataset' if clothing_dataset_key else 'upload',
            'session_id': session_id,
            
            # ENHANCED ANALYTICS FIELDS
            'clothing_filename': clothing_filename,
            'clothing_s3_key': reference_image_key,
            'clothing_gender': clothing_gender
        })

        
        # Prepare Nova Canvas request payload
        payload = {
            "taskType": "VIRTUAL_TRY_ON",
            "virtualTryOnParams": {
                "sourceImage": user_image_base64,
                "referenceImage": reference_image_base64,
                "maskType": "GARMENT",
                "garmentBasedMask": {"garmentClass": garment_class}
            }
        }

        print("Calling Nova Canvas...")
        # Call Bedrock
        response = bedrock.invoke_model(
            modelId="amazon.nova-canvas-v1:0",
            contentType="application/json",
            accept="application/json",
            body=json.dumps(payload)
        )

        response_body = json.loads(response['body'].read())
        generated_image_base64 = response_body['images'][0]
        
        # Save output image
        output_key = f"virtual_try_on_output/{timestamp}-{unique_id}.jpg"
        save_base64_image_to_s3(generated_image_base64, output_key, output_bucket)
        
        # Generate presigned URL for frontend
        print(f"Generating presigned URL for bucket: {output_bucket}, key: {output_key}")
        presigned_url = generate_presigned_url(output_bucket, output_key)
        print(f"Generated presigned URL: {presigned_url[:100]}..." if presigned_url else "Failed to generate presigned URL")
        
        if not presigned_url:
            print("ERROR: Presigned URL generation failed")
            return {
                "statusCode": 500,
                "headers": {"Access-Control-Allow-Origin": "*"},
                "body": json.dumps({"error": "Failed to generate presigned URL for result image"})
            }
        
        print("Virtual try-on completed successfully")

        # Return success response
        response_data = {
            "message": "Virtual try-on completed successfully",
            "processed_image_url": presigned_url,
            "session_id": session_id,
            "garment_type": garment_class,
            "article_type_hint": article_type_hint
        }
        print(f"Returning success response: {json.dumps(response_data)}")
        
        return {
            "statusCode": 200,
            "headers": {"Access-Control-Allow-Origin": "*"},
            "body": json.dumps(response_data)
        }

    except Exception as e:
        print(f"ERROR in virtual try-on: {str(e)}")
        print(f"Error type: {type(e).__name__}")
        import traceback
        print(f"Full traceback: {traceback.format_exc()}")
        
        return {
            "statusCode": 500,
            "headers": {"Access-Control-Allow-Origin": "*"},
            "body": json.dumps({"error": str(e), "error_type": type(e).__name__})
        }