import json
import base64
import boto3
import os
import io
import logging
from PIL import Image

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize AWS clients
s3 = boto3.client('s3')
lambda_client = boto3.client('lambda')

# Configuration
VIRTUAL_TRYON_FUNCTION = os.environ.get('VIRTUAL_TRYON_FUNCTION')
RECOMMEND_FUNCTION = os.environ.get('RECOMMEND_FUNCTION')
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
    """Lambda handler for the chatbot interface"""
    print("=== LAMBDA FUNCTION STARTED ===")
    logger.info("=== LAMBDA FUNCTION STARTED ===")
    try:
        logger.info(f"Event received: {json.dumps(event)}")
        print(f"Event received: {json.dumps(event)}")
        
        # Get HTTP method
        http_method = event.get('httpMethod', '')
        logger.info(f"HTTP method: {http_method}")
        print(f"HTTP method: {http_method}")
    
        # Handle OPTIONS request (CORS preflight)
        if http_method == 'OPTIONS':
            print(f"OPTIONS request for path: {event.get('path', '')}")
            logger.info(f"OPTIONS request for path: {event.get('path', '')}")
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
            logger.info("Serving HTML content")
            return {
                'statusCode': 200,
                'headers': {
                    'Content-Type': 'text/html',
                    'Access-Control-Allow-Origin': '*'
                },
                'body': get_html_content()
            }
    
        # Handle POST request
        if http_method == 'POST':
            path = event.get('path', '')
            print(f"POST request to path: '{path}'")
            logger.info(f"POST request to path: {path}")
            
            # Check if it's a simple test
            raw_body = event.get('body', '')
            if raw_body == 'test':
                print("Handling simple test request")
                return {
                    'statusCode': 200,
                    'headers': {'Access-Control-Allow-Origin': '*'},
                    'body': json.dumps({'message': 'Simple test successful'})
                }
            
            # Parse request body to determine action
            try:
                body = json.loads(raw_body)
                request_keys = list(body.keys())
                print(f"Request body keys: {request_keys}")
                
                if path.endswith('/recommend'):
                    print("Routing to recommendations")
                    return handle_recommendations(event)
                elif 'test' in body and body.get('test') == 'upload':
                    print("Handling test upload request")
                    return {
                        'statusCode': 200,
                        'headers': {'Access-Control-Allow-Origin': '*'},
                        'body': json.dumps({'message': 'Test upload successful'})
                    }
                elif 'image' in body and 'image_type' in body:
                    print("Routing to upload handler based on body content")
                    return handle_image_upload(event)
                else:
                    print(f"Routing to virtual try-on for path: {path}")
                    return handle_virtual_tryon(event)
            except:
                print(f"Routing to virtual try-on (JSON parse failed)")
                return handle_virtual_tryon(event)
    
        return {
            'statusCode': 405,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': 'Method not allowed'})
        }
    except Exception as e:
        logger.error(f"Unexpected error in lambda_handler: {str(e)}")
        return {
            'statusCode': 500,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': f'Internal server error: {str(e)}'})
        }

def get_html_content():
    try:
        logger.info("Generating HTML content")
        return '''<!DOCTYPE html>
<html>
<head>
    <title>Virtual Try-On Chatbot</title>
    <style>
        * { box-sizing: border-box; }
        body { 
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; 
            margin: 0; padding: 0; 
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
        }
        .chat-container { 
            max-width: 900px; margin: 0 auto; height: 100vh; 
            display: flex; flex-direction: column;
            background: white; box-shadow: 0 0 20px rgba(0,0,0,0.1);
        }
        .chat-header { 
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white; padding: 30px 20px; text-align: center;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }
        .chat-header h1 { margin: 0 0 10px 0; font-size: 2.2em; font-weight: 300; }
        .chat-header p { margin: 0; opacity: 0.9; font-size: 1.1em; }
        .chat-messages { 
            flex: 1; overflow-y: auto; padding: 30px; background: #f8f9fa;
        }
        .message { margin-bottom: 20px; }
        .bot-message { 
            background: white; padding: 20px; 
            border-radius: 20px 20px 20px 5px; margin-right: 80px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1); border-left: 4px solid #667eea;
        }
        .user-message { 
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white; padding: 15px 20px; 
            border-radius: 20px 20px 5px 20px; margin-left: 80px; text-align: right;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }
        .chat-input { 
            display: flex; padding: 25px; background: white;
            border-top: 1px solid #e9ecef; gap: 15px;
        }
        .chat-input input { 
            flex: 1; padding: 15px 20px; border: 2px solid #e9ecef;
            border-radius: 25px; font-size: 16px; outline: none;
            transition: all 0.3s ease;
        }
        .chat-input input:focus {
            border-color: #667eea; box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.1);
        }
        .chat-input button { 
            padding: 15px 25px; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white; border: none; border-radius: 25px; cursor: pointer;
            font-size: 16px; font-weight: 500; transition: all 0.3s ease; min-width: 100px;
        }
        .chat-input button:hover {
            transform: translateY(-2px); box-shadow: 0 5px 15px rgba(102, 126, 234, 0.4);
        }
        .recommend-btn { 
            background: linear-gradient(135deg, #4facfe 0%, #00f2fe 100%) !important;
            margin-top: 15px; padding: 12px 20px; border-radius: 20px;
        }
        .recommendations { 
            display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
            gap: 15px; margin: 20px 0;
        }
        .recommendation-item { 
            background: white; border: 2px solid #e9ecef; padding: 15px;
            border-radius: 15px; text-align: center; transition: all 0.3s ease;
            box-shadow: 0 2px 10px rgba(0,0,0,0.05);
        }
        .recommendation-item:hover {
            transform: translateY(-5px); box-shadow: 0 5px 20px rgba(0,0,0,0.1);
            border-color: #667eea;
        }
        .recommendation-item img { 
            width: 100%; height: 120px; object-fit: cover; border-radius: 10px;
        }
        .typing { color: #6c757d; font-style: italic; animation: pulse 1.5s infinite; }
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.5; } }
        .result-image { 
            max-width: 350px; border-radius: 15px; margin: 15px 0;
            box-shadow: 0 5px 20px rgba(0,0,0,0.1);
        }
        @media (max-width: 768px) {
            .chat-container { margin: 0; height: 100vh; }
            .bot-message { margin-right: 20px; }
            .user-message { margin-left: 20px; }
            .chat-input { padding: 15px; }
            .recommendations { grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); }
        }
    </style>
</head>
<body>
    <div class="chat-container">
        <div class="chat-header">
            <h1>Virtual Try-On Assistant</h1>
            <p>Upload your photo and clothing item to see how it looks on you!</p>
        </div>
        <div class="chat-messages" id="chatMessages">
            <div class="message">
                <div class="bot-message">
                    Hi! I'm your virtual try-on assistant. 
                    <br><br>Please upload:
                    <br>1. Your photo first (Click Upload button)
                    <br>2. Then the clothing item you want to try
                    <br><br>I'll show you how it looks and suggest similar items!
                    <br><br><em>Tip: Make sure your images are clear and well-lit for best results.</em>
                </div>
            </div>
        </div>
        <div class="chat-input">
            <input type="text" id="messageInput" placeholder="Type clothing type (shirt, dress, jacket, pants) after uploading..." onkeypress="handleKeyPress(event)">
            <input type="file" id="fileInput" accept="image/png,image/jpeg,image/jpg,image/gif,image/bmp,image/webp" style="display: none;" onchange="handleFileUpload(event)">
            <button onclick="document.getElementById('fileInput').click()">Upload</button>
            <button onclick="sendMessage()">Send</button>
        </div>
    </div>

    <script>
        let userPhoto = null;
        let clothingPhoto = null;
        let conversationState = 'initial';
        let lastClothingType = null;

        function addMessage(content, isUser = false) {
            const messagesDiv = document.getElementById('chatMessages');
            const messageDiv = document.createElement('div');
            messageDiv.className = 'message';
            messageDiv.innerHTML = `<div class="${isUser ? 'user-message' : 'bot-message'}">${content}</div>`;
            messagesDiv.appendChild(messageDiv);
            messagesDiv.scrollTop = messagesDiv.scrollHeight;
        }

        function showTyping() {
            addMessage('<span class="typing">Processing...</span>');
        }

        function removeTyping() {
            const messages = document.querySelectorAll('.typing');
            messages.forEach(msg => msg.parentElement.parentElement.remove());
        }

        function handleKeyPress(event) {
            if (event.key === 'Enter') {
                sendMessage();
            }
        }

        function handleFileUpload(event) {
            const file = event.target.files[0];
            if (file) {
                if (!file.type.startsWith('image/')) {
                    addMessage('Please upload an image file (PNG, JPEG, etc.)');
                    return;
                }
                
                if (file.size > 1 * 1024 * 1024) {
                    addMessage('Please upload an image smaller than 1MB.');
                    return;
                }
                
                const reader = new FileReader();
                reader.onload = async function(e) {
                    const base64Data = e.target.result.split(',')[1];
                    
                    // Store image immediately
                    const userId = 'chat_user_' + Date.now();
                    let imageType, message;
                    
                    if (!userPhoto) {
                        imageType = 'person';
                        message = 'Your photo uploaded and stored successfully!';
                        userPhoto = base64Data;
                    } else {
                        imageType = 'clothing';
                        message = 'Clothing item uploaded and stored successfully!';
                        clothingPhoto = base64Data;
                    }
                    
                    try {
                        console.log('Starting upload process...');
                        console.log('Uploading image:', { userId, imageType, dataLength: base64Data.length });
                        
                        console.log('Making fetch request to /upload');
                        // Check current URL and make absolute request
                        const currentUrl = window.location.origin + window.location.pathname;
                        console.log('Current URL:', currentUrl);
                        
                        // Test with minimal POST first
                        const testResponse = await fetch(currentUrl, {
                            method: 'POST',
                            headers: { 'Content-Type': 'text/plain' },
                            body: 'test'
                        });
                        
                        console.log('Test response status:', testResponse.status);
                        console.log('Test response headers:', testResponse.headers);
                        
                        if (!testResponse.ok) {
                            const errorText = await testResponse.text();
                            console.log('Test response error:', errorText);
                            throw new Error(`Test request failed: ${testResponse.status} - ${errorText}`);
                        }
                        
                        const response = await fetch(currentUrl, {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({
                                user_id: userId,
                                image: base64Data.substring(0, 1000), // Send only first 1000 chars for testing
                                image_type: imageType
                            })
                        });
                        console.log('Fetch request completed');
                        
                        console.log('Response status:', response.status);
                        const result = await response.json();
                        console.log('Response data:', result);
                        
                        if (response.ok) {
                            addMessage(message, true);
                            
                            if (!userPhoto || imageType === 'person') {
                                addMessage('Great! Now please upload the clothing item you want to try on.');
                                conversationState = 'user_photo_uploaded';
                            } else {
                                addMessage('Perfect! Now please type what type of clothing this is:<br>• shirt<br>• dress<br>• jacket<br>• pants');
                                conversationState = 'ready_for_tryon';
                            }
                        } else {
                            const errorMsg = result.error || result.message || 'Unknown error occurred';
                            addMessage('Error storing image: ' + errorMsg);
                            console.error('Upload error:', result);
                        }
                    } catch (error) {
                        console.error('Upload request failed:', error);
                        console.error('Error details:', error.stack);
                        addMessage('Error uploading image: ' + (error.message || 'Network error'));
                    }
                };
                reader.readAsDataURL(file);
            }
            event.target.value = '';
        }

        async function sendMessage() {
            const input = document.getElementById('messageInput');
            const message = input.value.trim();
            if (!message) return;

            addMessage(message, true);
            input.value = '';

            if (conversationState === 'ready_for_tryon' && userPhoto && clothingPhoto) {
                lastClothingType = message.toLowerCase();
                await handleVirtualTryOn(lastClothingType);
            } else if (!userPhoto) {
                addMessage('Please upload your photo first by clicking the Upload button');
            } else if (!clothingPhoto) {
                addMessage('Please upload the clothing item you want to try on.');
            } else {
                addMessage('Please specify the clothing type (shirt, dress, jacket, or pants).');
            }
        }

        async function handleVirtualTryOn(clothingType) {
            showTyping();
            try {
                const response = await fetch('/', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        user_id: 'chat_user_' + Date.now(),
                        clothing_type: clothingType,
                        person_image: userPhoto,
                        clothing_image: clothingPhoto
                    })
                });
                const data = await response.json();
                removeTyping();
                if (data.processed_image_url) {
                    const recommendBtn = '<button onclick="getRecommendations()" class="recommend-btn" style="margin-top: 10px; padding: 8px 16px; background-color: #2196F3; color: white; border: none; border-radius: 5px; cursor: pointer;">Get Similar Items</button>';
                    addMessage(`Here's how the ${clothingType} looks on you!<br><img src="${data.processed_image_url}" class="result-image"><br>${recommendBtn}`);
                    conversationState = 'tryon_complete';
                } else {
                    addMessage('Sorry, I couldn\\'t process the virtual try-on. Please try again.');
                }
            } catch (error) {
                removeTyping();
                addMessage('Sorry, there was an error. Please try again.');
            }
        }

        async function getRecommendations() {
            showTyping();
            try {
                const response = await fetch('/recommend', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        user_id: 'chat_user_' + Date.now(),
                        person_image: userPhoto,
                        clothing_type: lastClothingType
                    })
                });
                const data = await response.json();
                removeTyping();
                if (data.recommendations && data.recommendations.length > 0) {
                    let html = 'Here are similar items you might like:<div class="recommendations">';
                    data.recommendations.forEach(item => {
                        html += `<div class="recommendation-item"><img src="${item.url}" alt="Similar item"><p style="font-size: 12px; margin: 5px 0;">${item.type}</p></div>`;
                    });
                    html += '</div>Upload any of these items to try them on!';
                    addMessage(html);
                } else {
                    addMessage('Sorry, I couldn\\'t find similar items. Try uploading another clothing item!');
                }
            } catch (error) {
                removeTyping();
                addMessage('Sorry, there was an error getting recommendations. Please try again.');
            }
        }
    </script>
</body>
</html>'''
    except Exception as e:
        logger.error(f"Error generating HTML content: {str(e)}")
        return '<html><body><h1>Error loading page</h1></body></html>'

def handle_image_upload(event):
    """Handle immediate image upload and storage"""
    print("=== UPLOAD FUNCTION CALLED ===")
    logger.info("=== Processing image upload request ===")
    try:
        # Log the full event for debugging
        logger.info(f"Event path: {event.get('path')}")
        logger.info(f"Event method: {event.get('httpMethod')}")
        print(f"Event path: {event.get('path')}")
        print(f"Event method: {event.get('httpMethod')}")
        
        body_str = event.get('body', '{}')
        logger.info(f"Raw body length: {len(body_str)}")
        
        try:
            body = json.loads(body_str)
            logger.info(f"Parsed body keys: {list(body.keys())}")
        except json.JSONDecodeError as json_error:
            logger.error(f"JSON decode error: {str(json_error)}")
            return {
                'statusCode': 400,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'Invalid JSON in request body'})
            }
        
        user_id = body.get('user_id')
        image_data = body.get('image')
        image_type = body.get('image_type', 'upload')
        
        logger.info(f"Request params - user_id: {user_id}, image_type: {image_type}")
        logger.info(f"Image data present: {bool(image_data)}, length: {len(image_data) if image_data else 0}")
        
        if not user_id:
            logger.error("Missing user_id")
            return {
                'statusCode': 400,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'Missing user_id'})
            }
            
        if not image_data:
            logger.error("Missing image data")
            return {
                'statusCode': 400,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'Missing image data'})
            }
        
        # Check payload size before processing
        body_size = len(json.dumps(body))
        logger.info(f"Request body size: {body_size} bytes")
        
        if body_size > 6 * 1024 * 1024:  # 6MB API Gateway limit
            logger.error(f"Request too large: {body_size} bytes")
            return {
                'statusCode': 413,
                'headers': {
                    'Access-Control-Allow-Origin': '*',
                    'Access-Control-Allow-Methods': 'POST, OPTIONS',
                    'Access-Control-Allow-Headers': 'Content-Type'
                },
                'body': json.dumps({'error': 'Request too large. Please use a smaller image.'})
            }
        
        # Store the image
        logger.info("Calling store_uploaded_image function")
        stored_url = store_uploaded_image(image_data, user_id, image_type)
        
        if stored_url:
            logger.info(f"Image stored successfully: {stored_url}")
            return {
                'statusCode': 200,
                'headers': {
                    'Access-Control-Allow-Origin': '*',
                    'Access-Control-Allow-Methods': 'POST, OPTIONS',
                    'Access-Control-Allow-Headers': 'Content-Type'
                },
                'body': json.dumps({
                    'message': 'Image uploaded successfully',
                    'image_url': stored_url
                })
            }
        else:
            logger.error("store_uploaded_image returned None")
            return {
                'statusCode': 500,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'Failed to store image - check logs for details'})
            }
            
    except Exception as e:
        logger.error(f"Unexpected error in handle_image_upload: {str(e)}")
        logger.error(f"Exception type: {type(e).__name__}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        return {
            'statusCode': 500,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': f'Internal server error: {str(e)}'})
        }

def handle_recommendations(event):
    """Handle recommendation requests"""
    logger.info("Processing recommendation request")
    try:
        body = json.loads(event.get('body', '{}'))

        
        response = lambda_client.invoke(
            FunctionName=RECOMMEND_FUNCTION,
            InvocationType='RequestResponse',
            Payload=json.dumps({'body': json.dumps(body)})
        )
        
        payload = json.loads(response['Payload'].read().decode('utf-8'))
        logger.info(f"Recommendation response status: {payload.get('statusCode')}")
        return {
            'statusCode': payload.get('statusCode', 500),
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': payload.get('body', '{}')
        }
    except Exception as e:
        logger.error(f"Error in handle_recommendations: {str(e)}")
        return {
            'statusCode': 500,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': str(e)})
        }

def store_uploaded_image(image_base64, user_id, image_type):
    """Store uploaded image to S3 immediately"""
    try:
        logger.info(f"Starting image storage - user: {user_id}, type: {image_type}")
        
        if not image_base64:
            logger.error("No image data provided")
            return None
            
        if not UPLOAD_BUCKET:
            logger.error("UPLOAD_BUCKET environment variable not set")
            return None
            
        logger.info(f"Image data length: {len(image_base64)} characters")
        
        # Check if base64 data is too large for API Gateway (6MB limit)
        if len(image_base64) > 6 * 1024 * 1024:
            logger.error(f"Image data too large: {len(image_base64)} characters")
            return None
        
        # Decode image
        try:
            image_data = base64.b64decode(image_base64)
            logger.info(f"Decoded image data: {len(image_data)} bytes")
        except Exception as decode_error:
            logger.error(f"Base64 decode error: {str(decode_error)}")
            return None
        
        # Validate image format with error handling for truncated files
        try:
            from PIL import Image, ImageFile
            # Allow loading of truncated images
            ImageFile.LOAD_TRUNCATED_IMAGES = True
            
            img = Image.open(io.BytesIO(image_data))
            # Verify the image can be loaded
            img.verify()
            
            # Reopen for format check since verify() closes the image
            img = Image.open(io.BytesIO(image_data))
            supported_formats = ['PNG', 'JPEG', 'JPG', 'GIF', 'BMP', 'WEBP']
            if img.format not in supported_formats:
                logger.error(f"Unsupported format: {img.format}. Supported: {supported_formats}")
                return None
            format_type = img.format.lower() if img.format != 'JPEG' else 'jpeg'
            logger.info(f"Image format detected: {img.format}, using: {format_type}")
        except Exception as img_error:
            logger.error(f"Image validation error: {str(img_error)}")
            # Try to save anyway if it's just a validation issue
            logger.info("Attempting to save image despite validation error")
            format_type = 'jpeg'  # Default format
        
        # Save to S3
        bucket = UPLOAD_BUCKET
        if not bucket:
            print("ERROR: UPLOAD_BUCKET_NAME environment variable not set")
            logger.error("UPLOAD_BUCKET_NAME environment variable not found")
            return None
        
        print(f"Using bucket: {bucket}")
        logger.info(f"Using upload bucket: {bucket}")
            
        key = f"{user_id}/{image_type}.{format_type}"
        
        logger.info(f"Attempting S3 upload - Bucket: {bucket}, Key: {key}")
        
        try:
            print(f"Attempting S3 put_object - Bucket: {bucket}, Key: {key}")
            logger.info(f"S3 put_object params - Bucket: {bucket}, Key: {key}, ContentType: image/{format_type}")
            
            s3.put_object(
                Bucket=bucket,
                Key=key,
                Body=image_data,
                ContentType=f"image/{format_type}"
            )
            print(f"S3 upload successful: {key}")
            logger.info(f"Successfully stored {image_type} image: {key}")
            return f"s3://{bucket}/{key}"
        except Exception as s3_error:
            print(f"S3 ERROR: {str(s3_error)}")
            print(f"S3 ERROR TYPE: {type(s3_error).__name__}")
            logger.error(f"S3 upload error: {str(s3_error)}")
            logger.error(f"S3 error type: {type(s3_error).__name__}")
            return None
        
    except Exception as e:
        logger.error(f"Unexpected error in store_uploaded_image: {str(e)}")
        return None

def handle_virtual_tryon(event):
    """Handle virtual try-on requests"""
    logger.info("Processing virtual try-on request")
    try:
        body = json.loads(event.get('body', '{}'))

        
        # Store images immediately when received
        user_id = body.get('user_id')
        person_image = body.get('person_image')
        clothing_image = body.get('clothing_image')
        
        if person_image:
            person_url = store_uploaded_image(person_image, user_id, 'person')
            logger.info(f"Person image stored: {person_url}")
            
        if clothing_image:
            clothing_url = store_uploaded_image(clothing_image, user_id, 'clothing')
            logger.info(f"Clothing image stored: {clothing_url}")
        
        response = lambda_client.invoke(
            FunctionName=VIRTUAL_TRYON_FUNCTION,
            InvocationType='RequestResponse',
            Payload=json.dumps({'body': json.dumps(body)})
        )
        
        payload = json.loads(response['Payload'].read().decode('utf-8'))
        body_content = json.loads(payload.get('body', '{}'))
        
        # Generate presigned URLs for images
        if payload.get('statusCode') == 200:
            processed_s3_url = body_content.get('processed_image_url', '')
            if processed_s3_url.startswith('s3://'):
                parts = processed_s3_url.replace('s3://', '').split('/', 1)
                bucket, key = parts[0], parts[1]
                presigned_url = generate_presigned_url(bucket, key)
                if presigned_url:
                    body_content['processed_image_url'] = presigned_url
        
        logger.info(f"Virtual try-on response status: {payload.get('statusCode')}")
        return {
            'statusCode': payload.get('statusCode', 500),
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps(body_content)
        }
    except Exception as e:
        logger.error(f"Error in handle_virtual_tryon: {str(e)}")
        return {
            'statusCode': 500,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': str(e)})
        }