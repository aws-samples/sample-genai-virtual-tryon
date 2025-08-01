import boto3
import json
import base64
import os
import datetime
import uuid
import io

bedrock = boto3.client("bedrock-runtime")
s3 = boto3.client("s3")
rekognition = boto3.client("rekognition")

upload_bucket = os.environ.get("IMAGE_UPLOADS_BUCKET")       # input images bucket
output_bucket = os.environ.get("IMAGE_OUTPUTS_BUCKET")       # bucket to save output image

def get_base64_from_s3(key, bucket):
    response = s3.get_object(Bucket=bucket, Key=key)
    image_content = response['Body'].read()
    image_base64 = base64.b64encode(image_content).decode('utf-8')
    return image_base64

def save_base64_image_to_s3(base64_image, key, bucket):
    # decode the base64 string 
    image_bytes = base64.b64decode(base64_image)
    # jpeg content type
    content_type = "image/jpeg"
    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=image_bytes,
        ContentType=content_type
    )
    
# Using Rekognition to detect the garmet that is referenced 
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
    footwear_keywords = ['shoe', 'shoes', 'boot', 'boots', 'footwear', 'sneaker', 'sandal']
    upper_body_keywords = ['shirt', 'sweater', 'blouse', 'top', 'hoodie', 't-shirt']
    lower_body_keywords = ['pants', 'jeans', 'shorts', 'trouser', 'leggings']
    full_body_keywords = ['dress', 'gown', 'jumpsuit', 'trenchcoat', 'coat', 'jacket', 'suit', 'skirt', 'robe', 'overall']
    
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


def lambda_handler(event, context):
    user_image_key = event.get("user_image_key")
    reference_image_key = event.get("reference_image_key")

    if not user_image_key or not reference_image_key:
        return {
            "statusCode": 400,
            "body": "Missing S3 image keys in request"
        }

    try:
        # Load base64-encoded input images from S3
        user_image_base64 = get_base64_from_s3(user_image_key, upload_bucket)
        reference_image_base64 = get_base64_from_s3(reference_image_key, upload_bucket)

        # Detect garment type from reference image
        garment_class = detect_garment_type(reference_image_key, upload_bucket)
        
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
    

        response = bedrock.invoke_model(
            modelId="amazon.nova-canvas-v1:0",
            contentType="application/json",
            accept="application/json",
            body=json.dumps(payload)
        )

        response_body = json.loads(response['body'].read())
        generated_image_base64 = response_body['images'][0]
        
        # Create dynamic key using timestamp and UUID
        timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        unique_id = str(uuid.uuid4())[:8]
        output_key = f"virtual_try_on_output/{timestamp}-{unique_id}.jpg"
        save_base64_image_to_s3(generated_image_base64, output_key, output_bucket)
        return {
            "statusCode": 200,
            "body": json.dumps({
                "message": "Virtual try-on image generated and saved",
                "output_s3_key": output_key
            })
        }

    except Exception as e:
        return {
            "statusCode": 500,
            "body": f"Error: {str(e)}"
        }