import json
import base64
import boto3
import os
import io
from PIL import Image

# Initialize AWS clients
s3 = boto3.client('s3')
lambda_client = boto3.client('lambda')

# Configuration
VIRTUAL_TRYON_FUNCTION = os.environ.get('VIRTUAL_TRYON_FUNCTION')
UPLOAD_BUCKET = os.environ.get('UPLOAD_BUCKET_NAME')
PROCESSED_BUCKET = os.environ.get('PROCESSED_BUCKET_NAME')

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
    """Lambda handler for the virtual try-on web app"""
    
    # Get HTTP method
    http_method = event.get('httpMethod', '')
    
    # Handle OPTIONS request (CORS preflight)
    if http_method == 'OPTIONS':
        return {
            'statusCode': 200,
            'headers': {
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key,X-Amz-Security-Token',
                'Access-Control-Allow-Methods': 'GET,POST,OPTIONS'
            },
            'body': ''
        }
    
    # Handle GET request (initial page load)
    if http_method == 'GET':
        # Return HTML for the frontend
        html_content = """
        <!DOCTYPE html>
        <html>
        <head>
            <title>Clothing Virtual Try-On</title>
            <style>
                body { font-family: Arial, sans-serif; max-width: 800px; margin: 0 auto; padding: 20px; }
                h1 { color: #333; }
                .container { margin-top: 20px; }
                .form-group { margin-bottom: 15px; }
                label { display: block; margin-bottom: 5px; }
                select { width: 100%; padding: 8px; }
                button { background-color: #4CAF50; color: white; padding: 10px 15px; border: none; cursor: pointer; }
                .result { margin-top: 20px; }
                img { max-width: 100%; }
                .image-preview { margin-top: 10px; max-width: 200px; max-height: 200px; }
                .upload-section { display: flex; flex-wrap: wrap; gap: 20px; }
                .upload-box { flex: 1; min-width: 300px; border: 1px solid #ddd; padding: 15px; border-radius: 5px; }
            </style>
        </head>
        <body>
            <h1>Clothing Virtual Try-On</h1>
            <div class="container">
                <div class="upload-section">
                    <div class="upload-box">
                        <div class="form-group">
                            <label for="personImage">Upload Your Photo (PNG or JPEG):</label>
                            <input type="file" id="personImage" accept="image/png, image/jpeg">
                            <div id="personPreview" class="image-preview"></div>
                        </div>
                    </div>
                    <div class="upload-box">
                        <div class="form-group">
                            <label for="clothingImage">Upload Clothing Image (PNG or JPEG):</label>
                            <input type="file" id="clothingImage" accept="image/png, image/jpeg">
                            <div id="clothingPreview" class="image-preview"></div>
                        </div>
                    </div>
                </div>
                
                <div class="form-group">
                    <label for="clothingType">Select Clothing Type:</label>
                    <select id="clothingType">
                        <option value="shirt">Shirt/Top</option>
                        <option value="dress">Dress</option>
                        <option value="jacket">Jacket</option>
                        <option value="pants">Pants</option>
                    </select>
                </div>
                
                <button onclick="processImages()">Try On</button>
                <div id="loading" style="display: none;">Processing... This may take a moment.</div>
                <div id="result" class="result"></div>
            </div>
            
            <script>
                // Preview uploaded images
                document.getElementById('personImage').addEventListener('change', function(event) {
                    previewImage(event, 'personPreview');
                });
                
                document.getElementById('clothingImage').addEventListener('change', function(event) {
                    previewImage(event, 'clothingPreview');
                });
                
                function previewImage(event, previewId) {
                    const file = event.target.files[0];
                    if (file) {
                        const reader = new FileReader();
                        reader.onload = function(e) {
                            const preview = document.getElementById(previewId);
                            preview.innerHTML = `<img src="${e.target.result}" alt="Preview" class="image-preview">`;
                        }
                        reader.readAsDataURL(file);
                    }
                }
                
                async function processImages() {
                    const clothingType = document.getElementById('clothingType').value;
                    const personInput = document.getElementById('personImage');
                    const clothingInput = document.getElementById('clothingImage');
                    const resultDiv = document.getElementById('result');
                    const loadingDiv = document.getElementById('loading');
                    
                    if (!personInput.files || personInput.files.length === 0) {
                        resultDiv.innerHTML = '<p style="color: red;">Please select your photo.</p>';
                        return;
                    }
                    
                    if (!clothingInput.files || clothingInput.files.length === 0) {
                        resultDiv.innerHTML = '<p style="color: red;">Please select a clothing image.</p>';
                        return;
                    }
                    
                    const personFile = personInput.files[0];
                    const clothingFile = clothingInput.files[0];
                    
                    // Read person image
                    const personReader = new FileReader();
                    
                    personReader.onload = async function(e) {
                        const personBase64 = e.target.result.split(',')[1];
                        
                        // Read clothing image
                        const clothingReader = new FileReader();
                        
                        clothingReader.onload = async function(e2) {
                            const clothingBase64 = e2.target.result.split(',')[1];
                            
                            // Show loading
                            loadingDiv.style.display = 'block';
                            resultDiv.innerHTML = '';
                            
                            try {
                                // Call API
                                const response = await fetch(window.location.href, {
                                    method: 'POST',
                                    headers: {
                                        'Content-Type': 'application/json'
                                    },
                                    body: JSON.stringify({
                                        user_id: 'web_user_' + Date.now(),
                                        clothing_type: clothingType,
                                        person_image: personBase64,
                                        clothing_image: clothingBase64
                                    })
                                });
                                
                                const data = await response.json();
                                
                                // Hide loading
                                loadingDiv.style.display = 'none';
                                
                                if (data.processed_image_url) {
                                    resultDiv.innerHTML = `
                                        <h3>Result:</h3>
                                        <p>Virtual try-on completed successfully!</p>
                                        <img src="${data.processed_image_url}" alt="Processed Image">
                                    `;
                                } else if (data.error) {
                                    resultDiv.innerHTML = `<p style="color: red;">Error: ${data.error}</p>`;
                                }
                            } catch (error) {
                                loadingDiv.style.display = 'none';
                                resultDiv.innerHTML = `<p style="color: red;">Error: ${error.message}</p>`;
                            }
                        };
                        
                        clothingReader.readAsDataURL(clothingFile);
                    };
                    
                    personReader.readAsDataURL(personFile);
                }
            </script>
        </body>
        </html>
        """
        
        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'text/html',
                'Access-Control-Allow-Origin': '*'
            },
            'body': html_content
        }
    
    # Handle POST request (image processing)
    if http_method == 'POST':
        try:
            # Parse request body
            body = json.loads(event.get('body', '{}'))
            
            # Get parameters
            user_id = body.get('user_id')
            clothing_type = body.get('clothing_type')
            person_image = body.get('person_image')
            clothing_image = body.get('clothing_image')
            
            if not all([user_id, clothing_type, person_image, clothing_image]):
                return {
                    'statusCode': 400,
                    'headers': {'Access-Control-Allow-Origin': '*'},
                    'body': json.dumps({'error': 'Missing required parameters'})
                }
            
            # Call the virtual try-on Lambda function
            response = lambda_client.invoke(
                FunctionName=VIRTUAL_TRYON_FUNCTION,
                InvocationType='RequestResponse',
                Payload=json.dumps({
                    'body': json.dumps({
                        'user_id': user_id,
                        'clothing_type': clothing_type,
                        'person_image': person_image,
                        'clothing_image': clothing_image
                    })
                })
            )
            
            # Parse the response
            payload = json.loads(response['Payload'].read().decode('utf-8'))
            body_content = json.loads(payload.get('body', '{}'))
            
            # Generate presigned URLs for the images
            if payload.get('statusCode') == 200:
                # Extract S3 paths
                processed_s3_url = body_content.get('processed_image_url', '')
                
                if processed_s3_url.startswith('s3://'):
                    # Parse S3 URL
                    parts = processed_s3_url.replace('s3://', '').split('/', 1)
                    bucket = parts[0]
                    key = parts[1]
                    
                    # Generate presigned URL
                    presigned_url = generate_presigned_url(bucket, key)
                    
                    if presigned_url:
                        body_content['processed_image_url'] = presigned_url
            
            return {
                'statusCode': payload.get('statusCode', 500),
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps(body_content)
            }
            
        except Exception as e:
            print(f"Error: {str(e)}")
            return {
                'statusCode': 500,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': f'Internal server error: {str(e)}'})
            }
    
    # Handle unsupported methods
    return {
        'statusCode': 405,
        'headers': {'Access-Control-Allow-Origin': '*'},
        'body': json.dumps({'error': 'Method not allowed'})
    }