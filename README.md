# Clothing Virtual Try-On Application

This project implements a serverless web application that allows users to upload their photos and virtually try on clothing items using AWS services.

## Architecture

The solution uses the following AWS services:
- AWS Lambda: For both frontend and backend processing
- Amazon S3: For storing images
- Amazon Rekognition: For person detection
- Amazon Bedrock: For applying virtual clothing using generative AI
- Amazon API Gateway: For exposing the Lambda functions

## Prerequisites

- AWS CLI installed and configured
- AWS SAM CLI installed
- Python 3.9 or later
- An AWS account with appropriate permissions

## Deployment

1. Install the required dependencies:

```bash
pip install -r requirements.txt
```

2. Deploy the application using AWS SAM:

```bash
sam build
sam deploy --guided
```

3. Follow the prompts to complete the deployment.

4. After deployment, the SAM CLI will output the URL for the web application. Access this URL in your browser to use the application.

## How It Works

1. Users access the web application through their browser.
2. Users upload two images:
   - A photo of themselves
   - A photo of the clothing item they want to try on
3. Users select the type of clothing (shirt, dress, jacket, pants).
4. The images are sent to the backend Lambda function.
5. The Lambda function processes the images:
   - Validates the image formats
   - Detects the person in the first image using Amazon Rekognition
   - Applies the clothing from the second image onto the person using Amazon Bedrock's generative AI capabilities
   - Stores all images in S3
6. The processed image URL is returned to the web interface.
7. The user can view the virtual try-on result.

## Project Structure

- `virtual_tryon_lambda.py`: Backend Lambda function for image processing
- `streamlit_lambda.py`: Frontend Lambda function for the web interface
- `template.yaml`: CloudFormation template for deploying the application
- `requirements.txt`: Python dependencies for the Lambda functions

## Customization

### Adding New Clothing Types

To add new clothing types:
1. Update the clothing type dropdown in the HTML template in `streamlit_lambda.py`
2. Modify the `apply_virtual_clothing` function in `virtual_tryon_lambda.py` to handle the new clothing type
