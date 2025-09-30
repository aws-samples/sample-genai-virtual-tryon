"""
Web Frontend Lambda Function  
============================

Purpose: Serves the chatbot-style web interface and handles user interactions

Key Features:
- Chatbot-style HTML interface with drag-and-drop uploads
- Image upload handling and validation (1MB limit, multiple formats)
- Routes requests to appropriate Lambda functions (try-on, recommendations, search)
- Real-time processing feedback and status updates
- Mobile-responsive design with auto-triggered workflows
- CORS handling for web browser compatibility

Endpoints:
- GET /: Serves HTML chatbot interface
- POST /: Handles image uploads and routing
- POST /recommend: Routes to recommendation engine
- POST /text-search: Routes to text-based search
"""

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

# Add CloudWatch handler if not already present
if not logger.handlers:
    cloudwatch_handler = logging.StreamHandler()
    cloudwatch_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
    logger.addHandler(cloudwatch_handler)

# Initialize AWS clients
s3 = boto3.client('s3')
lambda_client = boto3.client('lambda')

# Configuration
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
        logger.info(f"Generated presigned URL for {bucket}/{key}")
        return response
    except Exception as e:
        logger.error(f"Error generating presigned URL: {str(e)}")
        return None

def handle_virtual_tryon_simple(body):
    """Simple virtual try-on handler"""
    logger.info("=== HANDLING VIRTUAL TRY-ON REQUEST ===")
    logger.info(f"Request body keys: {list(body.keys()) if isinstance(body, dict) else 'Not a dict'}")
    logger.info(f"Person image present: {'person_image' in body}")
    logger.info(f"Clothing image present: {'clothing_image' in body}")
    logger.info(f"Clothing dataset key present: {'clothing_dataset_key' in body}")
    
    try:
        if not os.environ.get('VIRTUAL_TRYON_FUNCTION'):
            logger.error("VIRTUAL_TRYON_FUNCTION environment variable not set")
            raise ValueError("Virtual try-on function not configured")
            
        logger.info(f"Invoking virtual try-on function: {os.environ.get('VIRTUAL_TRYON_FUNCTION')}")
        
        # Log the payload being sent
        payload = {'body': json.dumps(body)}
        logger.info(f"Payload size: {len(json.dumps(payload))} characters")
        
        response = lambda_client.invoke(
            FunctionName=os.environ.get('VIRTUAL_TRYON_FUNCTION'),
            Payload=json.dumps(payload)
        )
        
        # Check for Lambda execution errors
        if 'FunctionError' in response:
            logger.error(f"Lambda function error: {response['FunctionError']}")
            error_payload = response['Payload'].read().decode('utf-8')
            logger.error(f"Error payload: {error_payload}")
            return {
                'statusCode': 500,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': f'Lambda execution failed: {error_payload}'})
            }
        
        result_raw = response['Payload'].read().decode('utf-8')
        logger.info(f"Raw response from virtual try-on: {result_raw}")
        
        try:
            result = json.loads(result_raw)
        except json.JSONDecodeError as json_err:
            logger.error(f"Failed to parse JSON response: {json_err}")
            logger.error(f"Raw response was: {result_raw}")
            return {
                'statusCode': 500,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'Invalid JSON response from virtual try-on function'})
            }
        
        logger.info(f"Parsed virtual try-on response status: {result.get('statusCode')}")
        logger.info(f"Response body keys: {list(json.loads(result.get('body', '{}')).keys()) if result.get('body') else 'No body'}")
        
        return {
            'statusCode': result.get('statusCode', 200),
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': result.get('body', '{}')
        }
    except Exception as e:
        logger.error(f"Error in virtual try-on: {str(e)}", exc_info=True)
        return {
            'statusCode': 500,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': str(e)})
        }

def lambda_handler(event, context):
    """Lambda handler for the chatbot interface"""
    logger.info("=== LAMBDA FUNCTION STARTED ===")
    logger.info(f"Event received: {json.dumps(event)}")
    
    try:
        # Get HTTP method
        http_method = event.get('httpMethod', '')
        logger.info(f"HTTP method: {http_method}")
    
        # Handle OPTIONS request (CORS preflight)
        if http_method == 'OPTIONS':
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
            logger.info(f"POST request to path: {path}")
            
            # Check if it's a simple test
            raw_body = event.get('body', '')
            if raw_body == 'test':
                logger.info("Handling simple test request")
                return {
                    'statusCode': 200,
                    'headers': {'Access-Control-Allow-Origin': '*'},
                    'body': json.dumps({'message': 'Simple test successful'})
                }
            
            # Parse request body to determine action
            try:
                body = json.loads(raw_body)
                logger.info(f"Request body: {json.dumps(body)}")
                
                if path.endswith('/recommend'):
                    logger.info("Routing to recommendations handler")
                    return handle_recommendations(event)
                elif path.endswith('/styling'):
                    logger.info("Routing to styling handler")
                    return handle_styling(event)
                elif path.endswith('/text-search'):
                    logger.info("Routing to text search handler")
                    return handle_text_search(event)
                elif 'test' in body and body.get('test') == 'upload':
                    logger.info("Handling test upload request")
                    return {
                        'statusCode': 200,
                        'headers': {'Access-Control-Allow-Origin': '*'},
                        'body': json.dumps({'message': 'Test upload successful'})
                    }
                elif 'image' in body and 'image_type' in body:
                    logger.info("Routing to image upload handler")
                    return handle_image_upload(event)
                elif 'person_image' in body and ('clothing_image' in body or 'clothing_dataset_key' in body):
                    logger.info("Routing to virtual try-on handler (image or dataset key)")
                    return handle_virtual_tryon_simple(body)
                else:
                    logger.warning("Unknown request type")
                    return {
                        'statusCode': 400,
                        'headers': {'Access-Control-Allow-Origin': '*'},
                        'body': json.dumps({'error': 'Unknown request type'})
                    }
            except json.JSONDecodeError as e:
                logger.error(f"JSON parse error: {str(e)}")
                return {
                    'statusCode': 400,
                    'headers': {'Access-Control-Allow-Origin': '*'},
                    'body': json.dumps({'error': 'Invalid JSON format'})
                }
    
        return {
            'statusCode': 405,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': 'Method not allowed'})
        }
        
    except Exception as e:
        logger.error(f"Unexpected error in lambda_handler: {str(e)}", exc_info=True)
        return {
            'statusCode': 500,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': f'Internal server error: {str(e)}'})
        }

def handle_styling(event):
    """Handle styling tip requests"""
    logger.info("=== HANDLING STYLING REQUEST ===")
    try:
        styling_function = os.environ.get('STYLING_FUNCTION')
        if not styling_function:
            return {
                'statusCode': 500,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'Styling function not configured'})
            }
        
        response = lambda_client.invoke(
            FunctionName=styling_function,
            Payload=json.dumps(event)
        )
        
        result = json.loads(response['Payload'].read())
        return {
            'statusCode': result.get('statusCode', 200),
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': result.get('body', '{}')
        }
        
    except Exception as e:
        logger.error(f"Error in handle_styling: {str(e)}")
        return {
            'statusCode': 500,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': str(e)})
        }

def handle_text_search(event):
    """Handle text-based search requests"""
    logger.info("=== HANDLING TEXT SEARCH REQUEST ===")
    try:
        text_search_function = os.environ.get('TEXT_SEARCH_FUNCTION')
        if not text_search_function:
            return {
                'statusCode': 500,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'Text search function not configured'})
            }
        
        response = lambda_client.invoke(
            FunctionName=text_search_function,
            Payload=json.dumps(event)
        )
        
        result = json.loads(response['Payload'].read())
        return {
            'statusCode': result.get('statusCode', 200),
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': result.get('body', '{}')
        }
        
    except Exception as e:
        logger.error(f"Error in handle_text_search: {str(e)}")
        return {
            'statusCode': 500,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': str(e)})
        }

def handle_recommendations(event):
    """Handle recommendation requests"""
    logger.info("=== HANDLING RECOMMENDATION REQUEST ===")
    try:
        if not RECOMMEND_FUNCTION:
            logger.error("RECOMMEND_FUNCTION environment variable not set")
            raise ValueError("Recommendation function not configured")

        body = json.loads(event.get('body', '{}'))
        logger.info(f"Recommendation request body: {json.dumps(body)}")

        logger.info(f"Invoking recommendation function: {RECOMMEND_FUNCTION}")
        # Invoke synchronously so we can read the error if any
        resp = lambda_client.invoke(
            FunctionName=RECOMMEND_FUNCTION,
            InvocationType='RequestResponse',
            Payload=json.dumps({'body': json.dumps(body)})
        )

        # Surface Lambda-level errors (e.g., unhandled exceptions)
        if 'FunctionError' in resp:
            raw = resp['Payload'].read().decode('utf-8', errors='ignore')
            logger.error(f"RecommendFunction FunctionError: {resp['FunctionError']} payload={raw}")
            return {
                'statusCode': 502,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'RecommendFunction failed', 'details': raw})
            }

        # Normal path: pass through its response
        raw = resp['Payload'].read().decode('utf-8', errors='ignore')
        logger.info(f"RecommendFunction raw response: {raw}")

        try:
            payload = json.loads(raw)
        except Exception as e:
            logger.error(f"Could not parse RecommendFunction response as JSON: {e}")
            return {
                'statusCode': 502,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'Bad response from RecommendFunction', 'raw': raw})
            }

        return {
            'statusCode': payload.get('statusCode', 500),
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': payload.get('body', '{}')
        }

    except Exception as e:
        logger.error(f"Error in handle_recommendations: {str(e)}", exc_info=True)
        return {
            'statusCode': 500,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': str(e)})
        }

def handle_image_upload(event):
    """Handle immediate image upload and storage"""
    logger.info("=== PROCESSING IMAGE UPLOAD REQUEST ===")
    try:
        body = json.loads(event.get('body', '{}'))
        user_id = body.get('user_id')
        image_data = body.get('image')
        image_type = body.get('image_type', 'upload')
        
        logger.info(f"Upload request - User: {user_id}, Type: {image_type}")
        
        if not user_id or not image_data:
            logger.error("Missing required parameters")
            return {
                'statusCode': 400,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'Missing required parameters'})
            }
        
        stored_url = store_uploaded_image(image_data, user_id, image_type)
        
        if stored_url:
            logger.info(f"Image stored successfully: {stored_url}")
            return {
                'statusCode': 200,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({
                    'message': 'Image uploaded successfully',
                    'image_url': stored_url
                })
            }
        else:
            logger.error("Failed to store image")
            return {
                'statusCode': 500,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'Failed to store image'})
            }
            
    except Exception as e:
        logger.error(f"Error in handle_image_upload: {str(e)}", exc_info=True)
        return {
            'statusCode': 500,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': str(e)})
        }

def store_uploaded_image(image_base64, user_id, image_type):
    """Store uploaded image to S3"""
    try:
        logger.info(f"Storing image - User: {user_id}, Type: {image_type}")
        
        if not image_base64 or not UPLOAD_BUCKET:
            logger.error("Missing required parameters or configuration")
            return None
            
        # Decode image
        try:
            image_data = base64.b64decode(image_base64)
            logger.info(f"Decoded image size: {len(image_data)} bytes")
        except Exception as decode_error:
            logger.error(f"Base64 decode error: {str(decode_error)}")
            return None
        
        # Validate image
        try:
            img = Image.open(io.BytesIO(image_data))
            img.verify()
            img = Image.open(io.BytesIO(image_data))
            format_type = img.format.lower() if img.format != 'JPEG' else 'jpeg'
        except Exception as img_error:
            logger.error(f"Image validation error: {str(img_error)}")
            format_type = 'jpeg'
        
        # Save to S3
        key = f"{user_id}/{image_type}.{format_type}"
        logger.info(f"Saving to S3: {UPLOAD_BUCKET}/{key}")
        
        try:
            s3.put_object(
                Bucket=UPLOAD_BUCKET,
                Key=key,
                Body=image_data,
                ContentType=f"image/{format_type}"
            )
            logger.info(f"Successfully stored image: {key}")
            return f"s3://{UPLOAD_BUCKET}/{key}"
        except Exception as s3_error:
            logger.error(f"S3 upload error: {str(s3_error)}")
            return None
        
    except Exception as e:
        logger.error(f"Error in store_uploaded_image: {str(e)}", exc_info=True)
        return None

def get_html_content():
    try:
        logger.info("Generating HTML content")
        return r'''<!DOCTYPE html>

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
        .item-name { font-size: 13px; margin: 6px 0 0; font-weight: 600; }
        .recommendation-item img {
            width: 100%;
            height: 180px;              
            object-fit: contain;        
            border-radius: 10px;
            image-rendering: -webkit-optimize-contrast; 
            image-rendering: crisp-edges;               
        }
        .recommendation-item:hover img {
            filter: contrast(105%) saturate(110%);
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
            <input type="file" id="fileInput"
                   accept="image/png,image/jpeg,image/jpg,image/gif,image/bmp,image/webp"
                   style="display: none;"
                   onchange="window.handleFileUpload(event)">
            <button onclick="document.getElementById('fileInput').click()">Upload</button>
            <button onclick="sendMessage()">Send</button>
        </div>
    </div>

    <script>
      let userPhoto = null;
      let clothingPhoto = null;
      let conversationState = 'initial';
      let lastClothingType = null;
      const sessionUserId = 'chat_user_' + Math.random().toString(36).slice(2) + Date.now();
      function addMessage(content, isUser = false) {
        const messagesDiv = document.getElementById('chatMessages');
        const messageDiv = document.createElement('div');
        messageDiv.className = 'message';
        messageDiv.innerHTML = `<div class="${isUser ? 'user-message' : 'bot-message'}">${content}</div>`;
        messagesDiv.appendChild(messageDiv);
        messagesDiv.scrollTop = messagesDiv.scrollHeight;
      }
      function showTyping() { addMessage('<span class="typing">Processing...</span>'); }
      function removeTyping() {
        document.querySelectorAll('.typing').forEach(msg => msg.parentElement.parentElement.remove());
      }
      function handleKeyPress(e) { if (e.key === 'Enter') sendMessage(); }
      async function handleFileUpload(event) {
        const file = event.target.files[0];
        if (!file) { event.target.value = ''; return; }
        if (!file.type.startsWith('image/')) { addMessage('Please upload an image file.'); event.target.value=''; return; }
        if (file.size > 6 * 1024 * 1024)      { addMessage('Please upload an image smaller than 6MB.'); event.target.value=''; return; }
        const reader = new FileReader();
        reader.onload = async (e) => {
          try {
            const dataUrl    = e.target.result;              // e.g. "data:image/png;base64,..."
            const base64Data = dataUrl.split(',')[1];
            let imageType, humanMsg;
            if (!userPhoto) {
              imageType = 'person';
              humanMsg  = 'Your photo uploaded and stored successfully!';
              userPhoto = base64Data;
            } else {
              imageType    = 'clothing';
              humanMsg     = 'Clothing item uploaded and stored successfully!';
              clothingPhoto = base64Data;
              window.lastTriedOnDatasetKey = '';
            }
            // PREVIEW with correct MIME (use the whole dataUrl)
            const imgEl = `<img src="${dataUrl}" style="max-width:200px;border-radius:10px;margin:10px 0;">`;
            // Show preview immediately ONLY for clothing (person preview will be shown after upload succeeds)
            if (imageType !== 'person') {
            addMessage(`Perfect! Here's your clothing item:<br>${imgEl}<br>Processing your virtual try-on...`);
            }
            // Upload to backend
            const apiBase   = (window.location.origin + window.location.pathname).replace(/\/$/, '');
            const uploadUrl = `${apiBase}/upload`;
            console.log('Uploading to:', uploadUrl, 'type:', imageType, 'user:', sessionUserId, 'filename:', file.name);
            const resp = await fetch(uploadUrl, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                user_id: sessionUserId,
                image: base64Data,
                image_type: imageType,
                original_filename: file.name  // NEW: Capture original filename
              })
            });
            let resultText = '';
            try { resultText = await resp.text(); } catch {}
            console.log('Upload status:', resp.status, 'body:', resultText);
            let result = {};
            try { result = JSON.parse(resultText || '{}'); } catch {}
            if (!resp.ok) {
              addMessage('Upload warning: ' + (result.error || result.message || `HTTP ${resp.status}`));
            } else {
              if (imageType === 'person') {
                // Only the person upload gets the success toast + preview prompt
                addMessage(humanMsg, true);
                addMessage(`Great! Here's your photo:<br>${imgEl}<br>Now please upload the clothing item you want to try on.`);
                conversationState = 'user_photo_uploaded';
              }
                // For clothing uploads, we already showed the preview + "Processing..." above,
                // so we intentionally do NOT show the "Clothing item uploaded..." toast here.
            }
            // Auto-trigger try-on after clothing upload
            if (imageType !== 'person') {
              await handleVirtualTryOn();
            }
            } catch (err) {
              console.error('Upload failed:', err);
              addMessage('Upload error: ' + (err.message || 'Network error'));
            } finally {
              event.target.value = ''; // allow reselecting same file
            }
          };
        reader.onerror = (e) => {
          console.error('FileReader error:', e);
          addMessage('Could not read the selected file.');
          event.target.value = '';
        };
        reader.readAsDataURL(file);
      }


      const COLOR_WORDS = ['black','blue','navy','white','red','green','pink','grey','gray','brown','maroon','yellow','purple','beige','cream','orange'];
      function parseFilters(text) {
        const t = (text || '').toLowerCase();
        let color = COLOR_WORDS.find(c => new RegExp(`\\b${c}\\b`, 'i').test(t));
        if (color) color = (color === 'gray') ? 'Grey' : color.charAt(0).toUpperCase() + color.slice(1);
        let max_price, min_price;
        const mUnder = t.match(/under\s*\$?(\d+)/i); if (mUnder) max_price = parseFloat(mUnder[1]);
        const mOver  = t.match(/over\s*\$?(\d+)/i);  if (mOver)  min_price = parseFloat(mOver[1]);
        const mBetween = t.match(/\$?(\d+)\s*-\s*\$?(\d+)/); if (mBetween) { min_price = +mBetween[1]; max_price = +mBetween[2]; }
        const mType = t.match(/\b(jeans|dress|shirt|tshirt|t\-shirt|tee|trousers|pants|skirt|shorts|leggings|sweater|hoodie|jacket|top|blouse|sweatshirt|coat)\b/i);
        const article_hint = mType ? mType[1] : '';
        return { color, min_price, max_price, article_hint };
        }
        function isStylingQuery(message) {
          const stylingWords = ['styling', 'style', 'tips', 'advice', 'color', 'match', 'coordinate', 'fashion', 'outfit', 'look'];
          return stylingWords.some(word => message.toLowerCase().includes(word));
        }
        
        function isTextSearchQuery(message) {
          const searchWords = ['find', 'search', 'show', 'cheap', 'expensive', 'affordable', 'premium'];
          const clothingWords = ['jacket', 'dress', 'shirt', 'jeans', 'pants', 'hoodie', 'sweater'];
          const colorWords = ['black', 'blue', 'red', 'white', 'green', 'pink', 'grey', 'brown'];
          
          return searchWords.some(word => message.toLowerCase().includes(word)) ||
                 (clothingWords.some(word => message.toLowerCase().includes(word)) && 
                  (colorWords.some(word => message.toLowerCase().includes(word)) || 
                   ['cheap', 'expensive'].some(word => message.toLowerCase().includes(word))));
        }
        
        async function handleTextSearch(query) {
          showTyping();
          try {
            const apiBase = (window.location.origin + window.location.pathname).replace(/\/$/, '');
            const response = await fetch(`${apiBase}/text-search`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ query: query })
            });
            
            const data = await response.json();
            removeTyping();
            
            if (data.search_results && data.search_results.length > 0) {
              let resultsHtml = `${data.agent_response || data.message}<br><div class="recommendations">`;
              data.search_results.forEach(item => {
                const canTryOn = item.virtual_tryon && item.virtual_tryon.enabled;
                const tryOnButton = canTryOn && userPhoto ? 
                  `<button class="recommend-btn" onclick="tryThisItem('${item.image_url}', '${item.virtual_tryon.dataset_key}', '${item.name}')" style="margin-top:8px;padding:6px 10px;font-size:11px;">Try this on</button>` : 
                  (canTryOn ? '<div style="font-size:10px;color:#999;margin-top:5px;">Upload photo to try on</div>' : '');
                
                resultsHtml += `
                  <div class="recommendation-item">
                    <img src="${item.image_url}" alt="${item.name}">
                    <div class="item-name">${item.name}</div>
                    <div style="font-size:11px;color:#666;">${item.type} - ${item.color}</div>
                    <div style="font-size:12px;font-weight:bold;color:#333;">$${item.price}</div>
                    ${tryOnButton}
                  </div>`;
              });
              resultsHtml += '</div>';
              addMessage(resultsHtml);
            } else {
              addMessage(data.agent_response || data.message || 'No items found matching your search.');
            }
          } catch (error) {
            removeTyping();
            addMessage('Sorry, there was an error searching for items.');
          }
        }
        
        async function getStylingAdvice(query) {
          showTyping();
          try {
            const apiBase = (window.location.origin + window.location.pathname).replace(/\/$/, '');
            const response = await fetch(`${apiBase}/styling`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                query: query,
                person_image: userPhoto,
                user_gender: null
              })
            });
            const data = await response.json();
            removeTyping();
            if (data.advice) {
              addMessage(data.advice);
            } else {
              addMessage('Sorry, I couldn\'t provide styling advice right now.');
            }
          } catch (error) {
            removeTyping();
            addMessage('Sorry, there was an error getting styling advice.');
          }
        }
        
        async function sendMessage() {
          const input = document.getElementById('messageInput');
          const message = input.value.trim();
          if (!message) return;
          addMessage(message, true);
          input.value = '';
          
          if (isStylingQuery(message)) {
            await getStylingAdvice(message);
          } else if (isTextSearchQuery(message)) {
            await handleTextSearch(message);
          } else if ((conversationState === 'ready_for_tryon' || conversationState === 'tryon_complete') && userPhoto) {
            lastClothingType = message.toLowerCase();
            window.currentFilters = parseFilters(message);
            await getRecommendations(window.currentFilters);
          } else if (!userPhoto) {
            addMessage('Please upload your photo first by clicking the Upload button');
          } else if (!clothingPhoto) {
            addMessage('Please upload the clothing item you want to try on.');
          } else {
            addMessage('Please specify the clothing type (shirt, dress, jacket, or pants).');
          }
        }
        async function handleVirtualTryOn(clothingType, clothingDatasetKey) {
          console.log('=== VIRTUAL TRY-ON STARTED ===');
          console.log('userPhoto exists:', !!userPhoto);
          console.log('clothingPhoto exists:', !!clothingPhoto);
          console.log('clothingDatasetKey:', clothingDatasetKey);
          showTyping();
          try {
            const currentUrl = (window.location.origin + window.location.pathname).replace(/\/$/, '');
            const requestBody = {
              user_id: sessionUserId,
              person_image: userPhoto
            };
            if (clothingDatasetKey) requestBody.clothing_dataset_key = clothingDatasetKey;
            else requestBody.clothing_image = clothingPhoto;
            
            console.log('Sending request to:', currentUrl);
            console.log('Request body keys:', Object.keys(requestBody));
            
            const response = await fetch(currentUrl, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(requestBody)
            });
            
            console.log('Response status:', response.status);
            console.log('Response headers:', [...response.headers.entries()]);
            
            let data = {};
            const responseText = await response.text();
            console.log('Raw response text:', responseText);
            
            try {
              data = JSON.parse(responseText);
              console.log('Parsed response data:', data);
            } catch (parseError) {
              console.error('Failed to parse response as JSON:', parseError);
              console.log('Response was not valid JSON:', responseText);
            }
            
            removeTyping();
            
            if (data.processed_image_url) {
              console.log('SUCCESS: Got processed image URL:', data.processed_image_url);
              
              // Test if the URL is accessible
              const testImg = new Image();
              testImg.onload = function() {
                console.log('SUCCESS: Image loaded successfully');
                console.log('Image dimensions:', this.naturalWidth, 'x', this.naturalHeight);
              };
              testImg.onerror = function() {
                console.error('ERROR: Failed to load image from URL:', data.processed_image_url);
                addMessage('The virtual try-on completed, but there was an issue displaying the result image.');
              };
              testImg.src = data.processed_image_url;
              
              window.lastGarmentType = data.garment_type || '';
              window.lastArticleTypeHint = data.article_type_hint || ''; 
              const recommendBtn = '<button onclick="getRecommendations()" class="recommend-btn" style="margin-top: 10px; padding: 8px 16px; border: none; border-radius: 5px; cursor: pointer;">Get Similar Items</button>';
              
              const imageHtml = `<img src="${data.processed_image_url}" class="result-image" onload="console.log('Image displayed successfully')" onerror="console.error('Image display failed:', this.src)">`;
              addMessage(`Here's your virtual try-on result!<br>${imageHtml}<br>${recommendBtn}`);
              conversationState = 'tryon_complete';
            } else {
              console.error('ERROR: No processed_image_url in response');
              console.log('Available response keys:', Object.keys(data));
              addMessage('Sorry, I couldn\'t process the virtual try-on. Please try again.');
            }
          } catch (error) {
            console.error('Virtual try-on error:', error);
            console.error('Error stack:', error.stack);
            removeTyping();
            addMessage('Sorry, there was an error. Please try again.');
          }
        }
        async function getRecommendations() {
          showTyping();
          try {
            const apiBase = (window.location.origin + window.location.pathname).replace(/\/$/, '');
            const response = await fetch(`${apiBase}/recommend`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                user_id: sessionUserId,
                person_image: userPhoto,
                clothing_image: clothingPhoto,          // may be null
                clothing_dataset_key: window.lastTriedOnDatasetKey || '',  // NEW
                clothing_type: lastClothingType || '',
                garment_type: window.lastGarmentType || '',
                article_type_hint: window.lastArticleTypeHint || '',
                filters: window.currentFilters || {}
              })
            });
            const data = await response.json().catch(() => ({}));
            removeTyping();
            if (data.recommendations && data.recommendations.length > 0) {
              let html = 'Here are similar items you might like:<div class="recommendations">';
              data.recommendations.forEach(item => {
                const img  = item.image_url || '';
                const key  = (item.image_key || '').replace(/'/g, "\\'");
                const name = (item.name || '').replace(/'/g, "\\'");
                html += `
                  <div class="recommendation-item" onclick="tryThisItem('${img.replace(/'/g, "\\'")}', '${key}', '${name}')">
                    <img src="${img}" alt="Similar item">
                    <p class="item-name">${name}</p>
                    <p style="font-size:12px;margin:5px 0;">${item.type || ''}</p>
                    <p style="font-size:14px;margin:5px 0;font-weight:bold;color:#667eea;">$${item.price || '0'}</p>
                    <button class="recommend-btn" style="margin-top:8px;padding:8px 12px;border-radius:8px;">Try this on</button>
                  </div>`;
              });
              html += '</div>';
              addMessage(html);
              conversationState = 'ready_for_tryon';
            } else {
              addMessage('Sorry, I couldn\'t find similar items. Try uploading another clothing item!');
            }
          } catch (error) {
            removeTyping();
            addMessage('Sorry, there was an error getting recommendations. Please try again.');
          }
        }
        async function tryThisItem(imageUrl, imageKey, itemName='') {
          try {
            addMessage(itemName ? `Trying on: <b>${itemName}</b>` : 'Trying this item on you...', true);
            clothingPhoto = null; // don’t send both
            // Remember the dataset key for recommendations
            window.lastTriedOnDatasetKey = imageKey;
            // Trigger virtual try-on using the dataset key (S3 key from your index)
            await handleVirtualTryOn(undefined, imageKey);
          } catch (e) {
            console.error('tryThisItem error:', e);
            addMessage('Sorry, could not load this item to try on.');
          }
        }
        //Make functions available to inline HTML
        window.handleFileUpload   = handleFileUpload;
        window.sendMessage        = sendMessage;
        window.getRecommendations = getRecommendations;
        window.tryThisItem        = tryThisItem;
      </script>
</body>
</html>'''
    except Exception as e:
        logger.error(f"Error generating HTML content: {str(e)}")
        return '<html><body><h1>Error loading page</h1></body></html>'





