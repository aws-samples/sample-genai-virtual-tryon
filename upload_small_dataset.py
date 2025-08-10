import pandas as pd
import boto3
import json
import os
from io import StringIO
import random
import glob
from PIL import Image
import io

def setup_small_fashion_dataset():
    """Setup the Fashion Product Images dataset from the backup folder"""
    
    print("Setting up Fashion Product Images dataset...")
    
    # Dataset folder paths
    dataset_folder = 'fashion-dataset-backup'
    myntra_styles_path = os.path.join(dataset_folder, 'myntradataset', 'styles.csv')
    
    df = None
    
    # Try to load the Myntra styles.csv
    if os.path.exists(myntra_styles_path):
        print(f"✅ Found Myntra dataset: {myntra_styles_path}")
        df = load_csv_robust(myntra_styles_path, "Myntra dataset")
        if df is not None:
            print(f"📊 Loaded {len(df)} items from Myntra styles.csv")
    
    # If no dataset was loaded successfully, create sample data
    if df is None:
        print(f"❌ No dataset loaded successfully!")
        print("🔄 Creating sample dataset for testing...")
        df = create_sample_small_dataset()
    
    # Process the dataset
    processed_df = process_small_dataset(df)
    
    return processed_df

def load_csv_robust(file_path, dataset_name):
    """Load CSV file with robust error handling"""
    try:
        print(f"   📖 Loading {dataset_name}...")
        df = pd.read_csv(file_path)
        print(f"   ✅ Successfully loaded {len(df)} rows")
        return df
    except Exception as e:
        print(f"   ❌ Error loading {dataset_name}: {e}")
        return None

def process_small_dataset(df):
    """Process the fashion dataset for recommendations"""
    
    print("🧹 Processing dataset...")
    
    # Display the actual columns in the dataset
    print(f"📋 Dataset columns: {list(df.columns)}")
    print(f"📏 Dataset shape: {df.shape}")
    
    # Clean column names
    df.columns = df.columns.str.strip()
    
    # Fill missing values
    df['productDisplayName'] = df['productDisplayName'].fillna('Fashion Item')
    df['masterCategory'] = df['masterCategory'].fillna('Apparel')
    df['subCategory'] = df['subCategory'].fillna('General')
    df['articleType'] = df['articleType'].fillna('Clothing')
    df['baseColour'] = df['baseColour'].fillna('Multi')
    df['season'] = df['season'].fillna('All')
    df['usage'] = df['usage'].fillna('Casual')
    df['gender'] = df['gender'].fillna('Unisex')
    
    # Add pricing
    print("💰 Adding pricing information...")
    df['price'] = df.apply(generate_realistic_price, axis=1)
    
    # Create image URLs
    print("🖼️  Creating image URLs...")
    df['image_url'] = df['id'].apply(lambda x: f"images/{x}.jpg")
    
    # Create descriptions
    print("📝 Creating rich descriptions...")
    df['description'] = df.apply(create_rich_description, axis=1)
    
    # Remove rows with missing critical data
    df = df.dropna(subset=['productDisplayName', 'masterCategory'])
    
    print(f"✅ Processed {len(df)} items successfully")
    
    return df

def create_rich_description(row):
    """Create comprehensive description for embeddings"""
    
    parts = []
    
    # Core product info
    if pd.notna(row.get('productDisplayName')):
        parts.append(str(row['productDisplayName']))
    
    # Article type
    if pd.notna(row.get('articleType')):
        parts.append(str(row['articleType']))
    
    # Color information
    if pd.notna(row.get('baseColour')) and str(row['baseColour']).lower() not in ['nan', '']:
        parts.append(f"{row['baseColour']} colored")
    
    # Category information
    if pd.notna(row.get('masterCategory')):
        parts.append(f"{row['masterCategory']} item")
    
    if pd.notna(row.get('subCategory')):
        parts.append(f"in {row['subCategory']} category")
    
    # Usage context
    if pd.notna(row.get('usage')):
        parts.append(f"suitable for {row['usage']} occasions")
    
    # Seasonal information
    if pd.notna(row.get('season')):
        parts.append(f"perfect for {row['season']} season")
    
    # Gender targeting
    if pd.notna(row.get('gender')):
        parts.append(f"designed for {row['gender']}")
    
    # Join all parts with spaces
    description = ' '.join(parts)
    
    # Fallback if description is empty
    if not description.strip():
        description = "fashion clothing item"
    
    return description

def create_sample_small_dataset():
    """Create a sample dataset matching the small dataset structure"""
    
    print("🔄 Creating sample small dataset...")
    
    # Sample data with realistic fashion items
    sample_products = [
        {"name": "Classic Blue Denim Jeans Men", "category": "Apparel", "sub": "Bottomwear", "article": "Jeans", "color": "Blue", "usage": "Casual", "season": "All", "gender": "Men"},
        {"name": "Floral Print Summer Dress", "category": "Apparel", "sub": "Dresses", "article": "Dresses", "color": "Multi", "usage": "Casual", "season": "Summer", "gender": "Women"},
        {"name": "Black Leather Formal Shoes", "category": "Footwear", "sub": "Shoes", "article": "Formal Shoes", "color": "Black", "usage": "Formal", "season": "All", "gender": "Men"},
        {"name": "White Cotton Crew Neck Tshirt", "category": "Apparel", "sub": "Topwear", "article": "Tshirts", "color": "White", "usage": "Casual", "season": "Summer", "gender": "Unisex"},
        {"name": "Red Knitted Pullover Sweater", "category": "Apparel", "sub": "Topwear", "article": "Sweaters", "color": "Red", "usage": "Casual", "season": "Winter", "gender": "Women"}
    ]
    
    sample_data = []
    
    # Generate 500 sample items
    colors = ["Black", "Blue", "Red", "White", "Green", "Brown", "Navy Blue", "Grey", "Pink", "Maroon"]
    seasons = ["Summer", "Winter", "Fall", "Spring", "All"]
    usages = ["Casual", "Formal", "Sports", "Party", "Travel"]
    genders = ["Men", "Women", "Boys", "Girls", "Unisex"]
    
    for i in range(500):
        base_product = sample_products[i % len(sample_products)]
        
        # Add variation
        color = colors[i % len(colors)]
        season = seasons[i % len(seasons)]
        usage = usages[i % len(usages)]
        gender = genders[i % len(genders)]
        
        item = {
            'id': i + 1,
            'gender': gender,
            'masterCategory': base_product['category'],
            'subCategory': base_product['sub'],
            'articleType': base_product['article'],
            'baseColour': color,
            'season': season,
            'year': 2023,
            'usage': usage,
            'productDisplayName': f"{color} {base_product['article']} for {gender}"
        }
        sample_data.append(item)
    
    return pd.DataFrame(sample_data)

def convert_and_upload_images_to_s3(bucket_name):
    """Convert images to PNG and upload to S3"""
    print("\n📸 Starting image conversion and upload process...")
    
    s3 = boto3.client('s3')
    dataset_folder = '../datasets/fashion-dataset-backup'  # or '../datasets/fashion-dataset-backup' if outside
    
    # Check main images folder
    main_images = glob.glob(os.path.join(dataset_folder, 'images', '*.jpg'))
    print(f"Found {len(main_images)} images in main folder")
    
    # Check myntra images folder
    myntra_images = glob.glob(os.path.join(dataset_folder, 'myntradataset', 'images', '*.jpg'))
    print(f"Found {len(myntra_images)} images in Myntra folder")
    
    total_images = len(main_images) + len(myntra_images)
    uploaded = 0
    
    for image_path in main_images + myntra_images:
        try:
            # Open and convert image
            with Image.open(image_path) as img:
                # Convert to RGBA for PNG
                if img.mode != 'RGBA':
                    img = img.convert('RGBA')
                
                # Save as PNG in memory
                buffer = io.BytesIO()
                img.save(buffer, format='PNG', optimize=True)
                buffer.seek(0)
                
                # Get filename and change extension to .png
                filename = os.path.basename(image_path)
                filename_base = os.path.splitext(filename)[0]
                new_filename = f"{filename_base}.png"
                
                # Upload to S3
                s3_key = f'images/{new_filename}'
                s3.upload_fileobj(
                    buffer,
                    bucket_name,
                    s3_key,
                    ExtraArgs={
                        'ContentType': 'image/png'
                    }
                )
                
                uploaded += 1
                if uploaded % 10 == 0:
                    print(f"⚡ Converted and uploaded {uploaded}/{total_images} images...")
                
        except Exception as e:
            print(f"❌ Error processing {filename}: {e}")
    
    print(f"✅ Successfully converted and uploaded {uploaded}/{total_images} images")
    return uploaded



def upload_to_s3(df, bucket_name):
    """Upload the processed dataset to S3"""
    print(f"📤 Uploading dataset to S3 bucket: {bucket_name}")
    
    s3 = boto3.client('s3')
    
    try:
        # Upload CSV
        csv_buffer = StringIO()
        df.to_csv(csv_buffer, index=False)
        
        s3.put_object(
            Bucket=bucket_name,
            Key='fashion_dataset.csv',
            Body=csv_buffer.getvalue(),
            ContentType='text/csv'
        )
        
        # Upload JSON
        json_data = df.to_json(orient='records', indent=2)
        s3.put_object(
            Bucket=bucket_name,
            Key='fashion_dataset.json',
            Body=json_data,
            ContentType='application/json'
        )
        
        # Convert and upload images
        uploaded_images = convert_and_upload_images_to_s3(bucket_name)
        
        # Update image URLs in DataFrame to use .png extension
        df['image_url'] = df['id'].apply(lambda x: f"images/{x}.png")
        
        # Re-upload CSV and JSON with updated image URLs
        csv_buffer = StringIO()
        df.to_csv(csv_buffer, index=False)
        s3.put_object(
            Bucket=bucket_name,
            Key='fashion_dataset.csv',
            Body=csv_buffer.getvalue(),
            ContentType='text/csv'
        )
        
        json_data = df.to_json(orient='records', indent=2)
        s3.put_object(
            Bucket=bucket_name,
            Key='fashion_dataset.json',
            Body=json_data,
            ContentType='application/json'
        )
        
        print("\n✅ Upload completed!")
        print(f"   📁 CSV: s3://{bucket_name}/fashion_dataset.csv")
        print(f"   📁 JSON: s3://{bucket_name}/fashion_dataset.json")
        print(f"   🖼️  Images: {uploaded_images} files in s3://{bucket_name}/images/")
        print(f"   📊 Total items: {len(df)}")
        
        return True
        
    except Exception as e:
        print(f"❌ Error uploading to S3: {e}")
        return False


def generate_realistic_price(row):
    """Generate realistic prices based on category and type"""
    
    # Enhanced price mapping
    price_map = {
        'Apparel': {
            'Tshirts': (15, 45), 'Shirts': (25, 80), 'Jeans': (40, 120),
            'Trousers': (35, 100), 'Dresses': (50, 150), 'Tops': (20, 60),
            'Kurtas': (30, 90), 'Kurtis': (25, 70), 'Sweaters': (40, 120),
            'Jackets': (80, 250), 'Coats': (100, 300), 'Blazers': (60, 200),
            'Shorts': (20, 50), 'Skirts': (25, 75), 'Leggings': (15, 40),
            'Track Pants': (20, 60), 'Sweatshirts': (30, 80)
        },
        'Footwear': {
            'Casual Shoes': (50, 150), 'Formal Shoes': (80, 300),
            'Sneakers': (60, 200), 'Sandals': (25, 80), 'Sports Shoes': (70, 200),
            'Flip Flops': (10, 30), 'Boots': (80, 250), 'Heels': (60, 180)
        },
        'Accessories': {
            'Watches': (100, 500), 'Bags': (40, 200), 'Belts': (20, 80),
            'Sunglasses': (50, 200), 'Wallets': (25, 100), 'Backpacks': (50, 150),
            'Jewellery': (30, 300), 'Scarves': (15, 60), 'Caps': (15, 50),
            'Socks': (5, 20), 'Ties': (20, 60)
        },
        'Personal Care': {
            'Perfume and Body Mist': (25, 80), 'Deodorant': (10, 25)
        },
        'Free Items': {
            'Free Gifts': (0, 5)
        }
    }
    
    category = row.get('masterCategory', 'Apparel')
    article = row.get('articleType', 'Clothing')
    
    # Get price range
    if category in price_map and article in price_map[category]:
        min_price, max_price = price_map[category][article]
    else:
        # Default based on category
        if category == 'Footwear':
            min_price, max_price = (40, 120)
        elif category == 'Accessories':
            min_price, max_price = (20, 100)
        else:
            min_price, max_price = (20, 80)
    
    # Generate consistent price based on row data
    random.seed(hash(str(row.get('id', 1))))
    price = random.uniform(min_price, max_price)
    
    return round(price, 2)


def main():
    """Main function to process and upload the dataset"""
    
    print("=" * 70)
    print("🛍️  Fashion Dataset Uploader")
    print("📁 Working with folder: fashion-dataset-backup/")
    print("=" * 70)
    
    # Get stack name
    stack_name = input("Enter your CloudFormation stack name: ").strip()
    
    if not stack_name:
        print("❌ Stack name is required!")
        return
    
    try:
        # Get bucket name from CloudFormation
        cf = boto3.client('cloudformation')
        response = cf.describe_stacks(StackName=stack_name)
        
        bucket_name = None
        for output in response['Stacks'][0]['Outputs']:
            if output['OutputKey'] == 'DatasetBucketName':
                bucket_name = output['OutputValue']
                break
        
        if not bucket_name:
            print("⚠️  Could not find DatasetBucketName in stack outputs")
            bucket_name = input("Enter your dataset bucket name manually: ").strip()
            if not bucket_name:
                print("❌ Bucket name is required!")
                return
        
        print(f"✅ Found dataset bucket: {bucket_name}")
        
        # Process dataset
        df = setup_small_fashion_dataset()
        
        # Upload to S3
        success = upload_to_s3(df, bucket_name)
        
        if success:
            print("\n" + "=" * 70)
            print("🎉 DATASET UPLOAD COMPLETED SUCCESSFULLY!")
            print("=" * 70)
            print("\n📋 Next Steps:")
            print("1. 🚀 Trigger data ingestion:")
            print(f"   aws lambda invoke --function-name {stack_name}-DataIngestionFunction-XXX --payload '{{}}' response.json")
            print("\n2. 📄 Check results:")
            print("   cat response.json")
            print("\n3. 🌐 Test your application!")
            
            print(f"\n📊 Final Dataset Summary:")
            print(f"   - Total items: {len(df)}")
            print(f"   - Categories: {df['masterCategory'].nunique()}")
            print(f"   - Article types: {df['articleType'].nunique()}")
            print(f"   - Colors: {df['baseColour'].nunique()}")
            
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()