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

upload_bucket = os.environ.get("UPLOAD_BUCKET_NAME")
output_bucket = os.environ.get("PROCESSED_BUCKET_NAME")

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
    print("=== VIRTUAL TRY-ON FUNCTION CALLED ===")
    
    try:
        # Parse the incoming request body
        body = json.loads(event.get('body', '{}'))
        
        # Get base64 images from request
        person_image = body.get('person_image')
        clothing_image = body.get('clothing_image')
        
        if not person_image or not clothing_image:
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

        # Save clothing image
        reference_image_key = f"uploads/clothing/{timestamp}-{unique_id}.jpg"
        save_base64_image_to_s3(clothing_image, reference_image_key, upload_bucket)

        # Get base64 encoded images from S3
        user_image_base64 = get_base64_from_s3(user_image_key, upload_bucket)
        reference_image_base64 = get_base64_from_s3(reference_image_key, upload_bucket)

        # Detect garment type
        garment_class = detect_garment_type(reference_image_key, upload_bucket)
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
                "garment_type": garment_class
            })
        }

    except Exception as e:
        print(f"Error: {str(e)}")
        return {
            "statusCode": 500,
            "headers": {"Access-Control-Allow-Origin": "*"},
            "body": json.dumps({"error": str(e)})
        }
