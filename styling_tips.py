import boto3
import json
import base64
import os
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

def get_styling_advice(bedrock_client, user_query, person_image_base64=None, user_gender=None, clothing_items=None):
    """Get styling advice using Claude based on tried-on items"""
    try:
        # Build context with clothing items
        context = f"User question: {user_query}\n"
        if user_gender:
            context += f"User gender: {user_gender}\n"
        if clothing_items:
            context += f"Items user has tried on: {', '.join(clothing_items)}\n"
        
        prompt = f"""You are a professional fashion stylist. Provide styling advice in a structured format.

{context}

Format your response as:

**STYLING TIPS:**
• [Main styling tip 1]
• [Main styling tip 2]

**ACCESSORIES:**
• [Accessory 1 - why it works]
• [Accessory 2 - why it works]
• [Accessory 3 - why it works]

**SHOES:**
• [Shoe type 1 - occasion]
• [Shoe type 2 - occasion]

**COLOR COMBINATIONS:**
• [Color combo 1]
• [Color combo 2]

Keep each point concise and actionable."""

        response = bedrock_client.invoke_model(
            modelId="anthropic.claude-3-haiku-20240307-v1:0",
            contentType="application/json",
            accept="application/json",
            body=json.dumps({
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 300,
                "messages": [{"role": "user", "content": prompt}]
            })
        )
        
        result = json.loads(response.get('body').read())
        return result['content'][0]['text']
        
    except Exception as e:
        logger.error(f"Error getting styling advice: {e}")
        return "I'm having trouble providing styling advice right now. Please try again later."

def lambda_handler(event, context):
    """Lambda handler for styling tips"""
    logger.info("=== STYLING TIPS FUNCTION STARTED ===")
    
    try:
        bedrock = boto3.client('bedrock-runtime')
        
        # Parse request
        body = json.loads(event.get('body', '{}'))
        user_query = body.get('query', '')
        person_image_base64 = body.get('person_image')
        user_gender = body.get('user_gender')
        clothing_items = body.get('clothing_items', [])
        
        if not user_query:
            return {
                'statusCode': 400,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'Query is required'})
            }
        
        # Get styling advice
        advice = get_styling_advice(
            bedrock_client=bedrock,
            user_query=user_query,
            person_image_base64=person_image_base64,
            user_gender=user_gender,
            clothing_items=clothing_items
        )
        
        return {
            'statusCode': 200,
            'headers': {
                'Access-Control-Allow-Origin': '*',
                'Content-Type': 'application/json'
            },
            'body': json.dumps({
                'message': 'Styling advice generated successfully',
                'advice': advice
            })
        }
        
    except Exception as e:
        logger.error(f"Error in styling tips: {str(e)}")
        return {
            'statusCode': 500,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': str(e)})
        }