# Virtual Try-On Chatbot Application

A serverless web application that allows users to upload photos and virtually try on clothing items using AWS services through an interactive chatbot interface.

## Architecture

The solution uses the following AWS services:
- **AWS Lambda**: Three functions for frontend, backend processing, and recommendations
- **Amazon S3**: Three buckets for uploads, processed images, and clothing dataset
- **Amazon Rekognition**: For person detection in uploaded photos
- **Amazon Bedrock**: For AI-powered virtual clothing application and style analysis
- **Amazon API Gateway**: Regional endpoint for exposing Lambda functions
- **CloudWatch**: For logging and monitoring

## Prerequisites

- AWS CLI installed and configured with appropriate permissions
- AWS SAM CLI installed (version 1.50.0 or later)
- Python 3.9 or later
- An AWS account with permissions for Lambda, S3, API Gateway, Rekognition, and Bedrock

## Quick Start

### 1. Clone and Setup
```bash
git clone <repository-url>
cd genai_thoughtleadeship
```

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```
### 3. Replace stack_name and s3_prefix
```bash

# In samconfig.toml, replace the "stack_name" and "s3_prefix" with your stack name and s3 prefix before deploying. 

```

### 4. Deploy the Application
```bash
# Build the application
sam build

# Deploy with guided setup (first time)
sam deploy --guided

# For subsequent deployments
sam deploy
```

### 5. Upload Dataset
```bash

# Run the command to upload images to s3 bucket. The command also uploads the csv and json files.
                            
python mini_dataset_uploader.py     

```

### 6. Updating the dataset
```bash

# Run this command whenever you add/rename images or edit the csv so recommendations reflect the latest data. This will rebuild the index from what's in s3. Make sure to upload your new dataset to s3 before running this command. Replace "< YourDataIngestionFunctionName >" with the actual name of your Data Ingestion Function. 
                            
aws lambda invoke \            
  --function-name < YourDataIngestionFunctionName > \
  --payload '{}' \
  resp.json && cat resp.json
```

### 7. Access the Application
After deployment, SAM will output the web application URL:
```
WebAppUrl: https://{api-id}.execute-api.{region}.amazonaws.com/dev/
```

## How to Use the Chatbot

### Step 1: Upload Your Photo
1. Open the web application in your browser
2. Click the "Upload" button
3. Select a clear photo of yourself
4. Wait for confirmation: "Your photo uploaded successfully!"

### Step 2: Upload Clothing Item
1. Click "Upload" again
2. Select an image of the clothing item you want to try
3. Wait for confirmation: "Clothing item uploaded successfully!"

### Step 3: Specify Clothing Type
Type one of the following clothing types:
- `shirt`
- `dress` 
- `jacket`
- `pants`

### Step 4: View Results
- The chatbot will show you the virtual try-on result
- Click "Get Similar Items" to see recommendations

## Supported Image Formats

- **PNG** - Portable Network Graphics
- **JPEG/JPG** - Joint Photographic Experts Group
- **GIF** - Graphics Interchange Format
- **BMP** - Bitmap
- **WEBP** - Web Picture format

**File Size Limit**: 1MB per image

## Setting Up Clothing Dataset (Optional)

To enable recommendations, upload clothing images to the dataset S3 bucket:

### Bucket Structure:
```
{stack-name}-dataset-{account-id}/
├── clothing/
│   ├── shirt/
│   │   ├── shirt1.jpg
│   │   ├── shirt2.jpg
│   │   └── shirt3.jpg
│   ├── dress/
│   │   ├── dress1.jpg
│   │   ├── dress2.jpg
│   │   └── dress3.jpg
│   ├── jacket/
│   │   ├── jacket1.jpg
│   │   └── jacket2.jpg
│   └── pants/
│       ├── pants1.jpg
│       └── pants2.jpg
```

### Upload via AWS CLI:
```bash
# Get bucket name from SAM output
aws s3 cp clothing-images/ s3://your-dataset-bucket/clothing/ --recursive
```

## Project Structure

```
genai_thoughtleadeship/
├── README.md                 # This file
├── template.yaml            # CloudFormation/SAM template
├── requirements.txt         # Python dependencies
├── streamlit_lambda.py      # Frontend chatbot interface
├── virtual_tryon_lambda.py  # Virtual try-on processing
├── recommend.py             # Clothing recommendations
└── samconfig.toml          # SAM deployment configuration
```

## Lambda Functions

### 1. WebFrontendFunction (`streamlit_lambda.py`)
- **Purpose**: Serves the chatbot interface and handles image uploads
- **Endpoints**: 
  - `GET /` - Serves HTML chatbot interface
  - `POST /` - Handles image uploads and routing
  - `POST /recommend` - Processes recommendation requests
- **Memory**: 512MB
- **Timeout**: 30 seconds

### 2. VirtualTryOnFunction (`virtual_tryon_lambda.py`)
- **Purpose**: Processes virtual try-on using Bedrock AI
- **Features**: Person detection, image validation, AI clothing application
- **Memory**: 1024MB
- **Timeout**: 30 seconds

### 3. RecommendFunction (`recommend.py`)
- **Purpose**: Analyzes user style and suggests similar clothing
- **Features**: Style analysis, dataset querying, personalized recommendations
- **Memory**: 1024MB
- **Timeout**: 30 seconds

## S3 Buckets

### Upload Bucket (`{stack-name}-uploads-{account-id}`)
- Stores original user photos and clothing images
- Structure: `{user-id}/person.{format}`, `{user-id}/clothing.{format}`

### Processed Bucket (`{stack-name}-processed-{account-id}`)
- Stores virtual try-on results
- Structure: `{user-id}/{clothing-type}_result.{format}`

### Dataset Bucket (`{stack-name}-dataset-{account-id}`)
- Stores clothing images for recommendations
- Structure: `clothing/{type}/{image-name}.{format}`

## Monitoring and Debugging

### CloudWatch Logs
Monitor the application through CloudWatch log groups:
- `/aws/lambda/{stack-name}-WebFrontendFunction-{id}`
- `/aws/lambda/{stack-name}-VirtualTryOnFunction-{id}`
- `/aws/lambda/{stack-name}-RecommendFunction-{id}`

### Common Issues

**403 Forbidden Error**:
- Check API Gateway regional endpoint configuration
- Verify Lambda function permissions

**Image Upload Fails**:
- Ensure image is under 1MB
- Check supported formats (PNG, JPEG, GIF, BMP, WEBP)
- Verify S3 bucket permissions

**No Recommendations**:
- Upload clothing images to dataset bucket
- Check bucket structure matches expected format

## Customization

### Adding New Clothing Types
1. Update the clothing type validation in `virtual_tryon_lambda.py`
2. Add new categories to the dataset bucket structure
3. Update the chatbot instructions in `streamlit_lambda.py`

### Modifying AI Prompts
Edit the prompts in:
- `virtual_tryon_lambda.py` - Virtual try-on instructions
- `recommend.py` - Style analysis prompts

### Changing Image Limits
Update size limits in:
- `streamlit_lambda.py` - Frontend validation (JavaScript)
- `store_uploaded_image()` - Backend validation

## Security Considerations

- **Image Storage**: Implement S3 lifecycle policies to delete old images
- **Authentication**: Add user authentication for production use
- **Input Validation**: Images are validated for format and size
- **CORS**: Configured for web browser access
- **IAM**: Functions use least-privilege permissions

## Cost Optimization

- **S3 Lifecycle**: Set up automatic deletion of old images
- **Lambda Memory**: Adjust memory allocation based on usage patterns
- **API Gateway**: Monitor request patterns and optimize caching
- **Bedrock**: Monitor AI model usage and costs


## Contributing

1. Fork the repository
2. Create a feature branch
3. Make changes and test locally
4. Submit a pull request

## License

This project is licensed under the MIT License - see the LICENSE file for details.