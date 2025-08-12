# upload_images.py
import boto3
import os

def upload_images_to_s3(stack_name):
    """Upload images to S3 bucket"""
    try:
        # Get bucket name from CloudFormation
        cf = boto3.client('cloudformation')
        response = cf.describe_stacks(StackName=stack_name)
        
        dataset_bucket = None
        for output in response['Stacks'][0]['Outputs']:
            if output['OutputKey'] == 'DatasetBucketName':
                dataset_bucket = output['OutputValue']
                break
        
        if not dataset_bucket:
            print("❌ Could not find dataset bucket")
            return
        
        print(f"📦 Using bucket: {dataset_bucket}")
        
        # Upload images from both directories
        s3 = boto3.client('s3')
        base_dir = 'fashion-dataset-backup'
        
        # Upload from main images directory
        main_images_dir = os.path.join(base_dir, 'images')
        if os.path.exists(main_images_dir):
            print(f"📤 Uploading images from {main_images_dir}...")
            for image in os.listdir(main_images_dir):
                if image.endswith(('.jpg', '.jpeg', '.png')):
                    source_path = os.path.join(main_images_dir, image)
                    s3_key = f'images/{image}'
                    print(f"  Uploading {image}")
                    s3.upload_file(
                        source_path,
                        dataset_bucket,
                        s3_key,
                        ExtraArgs={'ContentType': 'image/jpeg'}
                    )
        
        # Upload from myntradataset/images directory
        myntra_images_dir = os.path.join(base_dir, 'myntradataset', 'images')
        if os.path.exists(myntra_images_dir):
            print(f"📤 Uploading images from {myntra_images_dir}...")
            for image in os.listdir(myntra_images_dir):
                if image.endswith(('.jpg', '.jpeg', '.png')):
                    source_path = os.path.join(myntra_images_dir, image)
                    s3_key = f'images/{image}'
                    print(f"  Uploading {image}")
                    s3.upload_file(
                        source_path,
                        dataset_bucket,
                        s3_key,
                        ExtraArgs={'ContentType': 'image/jpeg'}
                    )
        
        print("✅ Image upload complete!")
        
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    stack_name = input("Enter your CloudFormation stack name: ").strip()
    upload_images_to_s3(stack_name)