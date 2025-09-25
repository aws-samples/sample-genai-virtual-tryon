# Virtual Try-On GenAI Application

A production-ready serverless application that combines AI-powered virtual clothing try-on with intelligent fashion recommendations using AWS AI services.

[![AWS](https://img.shields.io/badge/AWS-Serverless-orange)](https://aws.amazon.com/)
[![Python](https://img.shields.io/badge/Python-3.9+-blue)](https://python.org/)
[![AI](https://img.shields.io/badge/AI-Bedrock%20%7C%20Nova%20Canvas-green)](https://aws.amazon.com/bedrock/)
[![License](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)

## Features

- **AI Virtual Try-On**: Amazon Nova Canvas for realistic clothing application
- **Smart Search**: Natural language queries with goal-oriented results ("blue dress under $100")
- **Personalized Recommendations**: Multimodal AI with clothing recommendations
- **Business Analytics**: User behavior tracking and retail insights



### System Flow
```
User Upload → API Gateway → Lambda Functions → AI Processing → Results
     ↓              ↓              ↓              ↓           ↓
 Web Browser → S3 Storage → Bedrock AI → OpenSearch → Analytics
```


### Components
- **5 Lambda Functions**: Frontend, Virtual Try-On, Recommendations, Data Ingestion, Text Search
- **3 S3 Buckets**: User uploads, processed images, fashion dataset (60+ items)
- **OpenSearch Serverless**: Vector similarity search with kNN indexing
- **DynamoDB**: User analytics with enhanced gender tracking
- **API Gateway**: RESTful endpoints with CORS support
- **Amazon Bedrock**: Nova Canvas (try-on) + Titan (embeddings)
- **AWS Rekognition**: Person detection and image analysis

## Quick Start

### Prerequisites
- AWS CLI configured with appropriate permissions
- AWS SAM CLI (version 1.50.0+)
- Python 3.9+
- AWS account with Bedrock, Lambda, S3, OpenSearch access

### 1. Deploy Infrastructure
```bash
# Clone repository
git clone <your-repository-url>
cd VirtualTryOne-GenAI

# Install dependencies and deploy
pip install -r requirements.txt
sam build
sam deploy --guided  # Creates samconfig.toml automatically

# Subsequent deployments
sam deploy
```

### 2. Setup Fashion Dataset
```bash
# Upload 60+ fashion items to S3
python mini_dataset_uploader.py

# Build searchable vector index

# Note: Run this command whenever you add/rename images or edit the csv so recommendations reflect the latest data. This will rebuild the index from what's in s3. Make sure to upload your new dataset to s3 before running this command. 

#Replace "< YourDataIngestionFunctionName >" with the actual name of your Data Ingestion Function. 
                            

aws lambda invoke \
  --function-name <YourStackName>-DataIngestionFunction-<ID> \
  --payload '{}' \
  response.json
```

### 3. Access Application
```bash
# Get your web app URL from SAM output:
# WebAppUrl: https://{api-id}.execute-api.{region}.amazonaws.com/dev/
```

## How It Works

### User Journey
1. **Upload Photo**: User uploads their photo via drag-and-drop interface
2. **Choose Clothing**: Upload own clothing or search the fashion dataset
3. **AI Processing**: Nova Canvas applies clothing with realistic fit
4. **Get Recommendations**: AI suggests similar items based on preferences
5. **Analytics**: User behavior tracked for business insights

### Search Examples
```
"Show blue dresses"              → Price-filtered results
"show jackets under $80"         → Category and price filtering
```

## Sample Test Images

The repository includes sample test images in the `sample-images/` folder that you can use to try out the application:

- **Person Source Images**: Well-lit example base photos that work best with the virtual try-on
- **Clothing Reference Images**: Clean reference product shots for optimal results


These samples help you understand what types of images produce the best results and provide a quick way to test the application without needing your own photos.

## Lambda Functions

| Function | Purpose | Key Features |
|----------|---------|--------------|
| **WebFrontend** | Chatbot interface | Drag-and-drop uploads, request routing, CORS |
| **VirtualTryOn** | AI try-on processing | Nova Canvas integration, garment detection, analytics |
| **Recommend** | AI recommendations | Multimodal embeddings, gender-aware matching |
| **DataIngestion** | Dataset processing | Vector indexing, batch processing, metadata extraction |
| **TextSearch** | Smart search | Goal-oriented agent, natural language processing |

## Analytics

View business insights with the analytics dashboard:

```bash
python quick_analytics.py
```

**Sample Output:**
```
VIRTUAL TRY-ON QUICK ANALYTICS
========================================

USER STATS:
   Total try-ons: 156
   Unique users: 23
   Avg per user: 6.8

CLOTHING CATEGORIES:
   FULL_BODY       89 (57.1%)
   UPPER_BODY      45 (28.8%)
   LOWER_BODY      22 (14.1%)

MOST POPULAR CLOTHING FROM RETAILER:
    12x  Blue Long Sleeve Elegant Dress
     8x  Multi Jackets
     6x  Pink Dress
```

## Project Structure

```
VirtualTryOne-GenAI/
├── README.md                    # This guide
├── template.yaml               # AWS SAM infrastructure
├── requirements.txt            # Python dependencies
├── samconfig.toml              # Deployment configuration
│
├── Lambda Functions
│   ├── streamlit_lambda.py     # Web frontend & chatbot
│   ├── virtual_tryon_lambda.py # AI virtual try-on engine
│   ├── recommend.py            # Recommendation engine
│   ├── data_ingestion.py       # Dataset processing
│   └── text_based_search.py    # Smart fashion search
│
├── Utilities
│   ├── quick_analytics.py      # Analytics dashboard
│   ├── mini_dataset_uploader.py # Dataset uploader
│   └── get_function_name.py    # Helper utilities
│
└── Dataset
    ├── fashion_dataset.csv     # Fashion metadata
    └── datasets/small-fashion-dataset/images/ # Fashion images
```

## Monitoring & Troubleshooting

### CloudWatch Logs
Monitor through log groups:
- `/aws/lambda/{stack-name}-WebFrontendFunction-{id}`
- `/aws/lambda/{stack-name}-VirtualTryOnFunction-{id}`
- `/aws/lambda/{stack-name}-RecommendFunction-{id}`


## Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit changes (`git commit -m 'Add amazing feature'`)
4. Push to branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

