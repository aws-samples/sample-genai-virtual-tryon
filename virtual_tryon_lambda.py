import boto3
import json
import base64
import os
import datetime
import uuid
import io
from PIL import Image

bedrock = boto3.client("bedrock-runtime")
s3 = boto3.client("s3")
rekognition = boto3.client("rekognition")

upload_bucket  = os.environ.get("UPLOAD_BUCKET_NAME")
output_bucket  = os.environ.get("PROCESSED_BUCKET_NAME")
dataset_bucket = os.environ.get("DATASET_BUCKET_NAME")  # <-- NEW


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
        return s3.generate_presigned_url('get_object',
                                       Params={'Bucket': bucket, 'Key': key},
                                       ExpiresIn=expiration)
    except Exception as e:
        print(f"Error generating presigned URL: {str(e)}")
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
        # (intentionally NOT jacket/coat/skirt)
    ]



    #footwear_keywords = ['shoe', 'shoes', 'boot', 'boots', 'footwear', 'sneaker', 'sandal']
    #upper_body_keywords = ['shirt', 'sweater', 'blouse', 'top', 'hoodie', 't-shirt']
    #lower_body_keywords = ['pants', 'jeans', 'shorts', 'trouser', 'leggings']
    #full_body_keywords = ['dress', 'gown', 'jumpsuit', 'trenchcoat', 'coat', 'jacket', 'suit', 'skirt', 'robe', 'overall']
    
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
       # ('Shirts',    ['shirt','dress shirt','button-down','collared shirt','blouse']),
        ('Tshirts',   ['t-shirt','tee','jersey top','crew neck','graphic tee']),
        ('Jeans',     ['jeans','denim pants','denim']),
        ('Trousers',  ['trousers','pants','chinos','slacks','sweatpants','joggers','track pants']),
        ('Shorts',    ['shorts','bermuda shorts']),
        ('Skirts',    ['skirt']),
        ('Leggings',  ['leggings','tights','yoga pants']),
        ('Dresses',   ['dress','gown','sundress','evening dress']),
        ('Sneakers',  ['sneaker','trainer','running shoe','athletic shoe']),
        ('Boots',     ['boot','ankle boot','chelsea boot']),
        ('Heels',     ['heel','stiletto','pump']),
        ('Flats',     ['flat','loafer','ballet flat','oxford','derby','moccasin']),
    ]
    for artype, synonyms in ARTICLE_MAP:
        if any(s in labels for s in synonyms):
            return artype
    return None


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


def lambda_handler(event, context):
    print("=== VIRTUAL TRY-ON FUNCTION CALLED ===")
    
    try:
        # Parse the incoming request body
        body = json.loads(event.get('body', '{}'))
        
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



        # Detect garment type
        garment_class = detect_garment_type(reference_image_key, upload_bucket)

        # detect specific article type to keep recommendations in-family
        article_type_hint = detect_article_type(reference_image_key, upload_bucket)
        print(f"Detected article_type_hint: {article_type_hint}")
        print(f"Detected garment type: {garment_class}")
        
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
        presigned_url = generate_presigned_url(output_bucket, output_key)
        
        print("Virtual try-on completed successfully")

        # Return success response
        return {
            "statusCode": 200,
            "headers": {"Access-Control-Allow-Origin": "*"},
            "body": json.dumps({
                "message": "Virtual try-on completed successfully",
                "processed_image_url": presigned_url,
                "garment_type": garment_class,
                "article_type_hint": article_type_hint
            })
        }

    except Exception as e:
        print(f"Error: {str(e)}")
        return {
            "statusCode": 500,
            "headers": {"Access-Control-Allow-Origin": "*"},
            "body": json.dumps({"error": str(e)})
        }
