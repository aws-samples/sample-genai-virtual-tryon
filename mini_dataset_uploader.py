# mini_dataset_uploader.py
import boto3, os, csv, json, re, sys
from io import StringIO
from botocore.exceptions import ClientError

# ---- CONFIG ----
LOCAL_IMAGES_DIR = os.path.join("datasets", "small-fashion-dataset", "images")
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp"}
COLOR_WORDS = {
    "black","blue","navy","white","red","green","pink",
    "grey","gray","brown","maroon","yellow","purple","beige","cream","orange", "melon", "khaki"
}
ARTICLE_RULES = [
    # (regex, masterCategory, subCategory, articleType)
    (r"hoodie",      "Apparel", "Topwear",   "Hoodies"),
    (r"sweater",     "Apparel", "Topwear",   "Sweaters"),
    (r"cardigan",    "Apparel", "Topwear",   "Sweaters"),
    (r"t[\-_ ]?shirt|tee\b", "Apparel", "Topwear",   "Tshirts"),
    (r"\bshirt\b",   "Apparel", "Topwear",   "Shirts"),
    (r"top\b",       "Apparel", "Topwear",   "Tops"),
    (r"jacket|coat", "Apparel", "Topwear",   "Jackets"),
    (r"dress",       "Apparel", "Dresses",   "Dress"),
    (r"jumpsuit",    "Apparel", "Dresses",   "Jumpsuits"),
    (r"\bjeans?\b|denim", "Apparel", "Bottomwear", "Jeans"),
    (r"trousers?|pants?|chinos?", "Apparel", "Bottomwear", "Trousers"),
    (r"shorts?",     "Apparel", "Bottomwear", "Shorts"),
    (r"leggings?",   "Apparel", "Bottomwear", "Leggings"),
    (r"skirt",       "Apparel", "Bottomwear", "Skirts"),
    (r"sneakers?|shoes?|boots?", "Footwear", "Shoes", "Sneakers"),
]

def generate_enhanced_display_name(filename, color, article_type):
    """Generate enhanced display names from filename"""
    fn_lower = filename.lower().replace("_", " ").replace("-", " ")
    
    # Extract descriptive words
    style_words = []
    
    # Enhanced style descriptors to catch more variations
    style_descriptors = [
        'long sleeve', 'v neck', 'side cutout', 'summer', 'winter', 'casual', 
        'formal', 'flowy', 'fitted', 'vintage', 'modern', 'elegant', 'sporty', 
        'bohemian', 'classic', 'midi', 'maxi', 'mini', 'short', 'sleeveless', 
        'lace', 'cutout', 'sleeve', 'neck'
    ]
    
    # Look for multi-word descriptors first
    if 'long sleeve' in fn_lower:
        style_words.append('Long Sleeve')
    if 'v neck' in fn_lower:
        style_words.append('V-Neck')
    if 'side cutout' in fn_lower:
        style_words.append('Side Cutout')
    
    # Then look for single-word descriptors (avoiding duplicates)
    for descriptor in style_descriptors:
        if descriptor in fn_lower and descriptor not in ['sleeve', 'neck', 'long sleeve', 'v neck', 'side cutout']:
            style_word = descriptor.replace(' ', ' ').title()
            if style_word not in style_words:
                style_words.append(style_word)
    
    # Build enhanced name
    parts = [color]
    parts.extend(style_words)
    parts.append(article_type)
    
    return " ".join(parts)

def infer_article(filename_noext):
    name = filename_noext.lower().replace("_"," ").replace("-"," ")
    for pat, mc, sc, at in ARTICLE_RULES:
        if re.search(pat, name):
            return mc, sc, at
    # default
    return "Apparel", "Topwear", "Tops"

def infer_color(filename_noext):
    name = filename_noext.lower().replace("_", " ").replace("-", " ")  # Replace underscores
    print(f"  Debug: Checking color in: '{name}'")
    
    for c in COLOR_WORDS:
        if c in name:  # Remove \b word boundary requirement
            c2 = "Grey" if c == "gray" else c.title()
            print(f"  Debug: Found color: {c} -> {c2}")
            return c2
    print(f"  Debug: No color found, returning Multi")
    return "Multi"

def infer_gender(filename_noext):
    name = filename_noext.lower().replace("_", " ").replace("-", " ")
    print(f"  Debug: Checking gender for '{filename_noext}' -> '{name}'")
    
    # Fix the order - check women/ladies first to avoid "men" matching in "women"
    if re.search(r"\b(?:women|woman|female|girl|ladies)\b", name):
        print(f"    -> Found Women keywords")
        return "Women"
    elif re.search(r"\b(?:men|male|boy)\b", name):  # Use word boundaries
        print(f"    -> Found Men keywords") 
        return "Men"
    
    print(f"    -> No gender keywords found, defaulting to Unisex")
    return "Unisex"

def price_for(mc, at):
    base = {
        ("Apparel","Tshirts"): (15,45),
        ("Apparel","Shirts"): (25,80),
        ("Apparel","Jeans"): (40,120),
        ("Apparel","Trousers"): (35,100),
        ("Apparel","Dress"): (50,150), 
        ("Apparel","Tops"): (20,60),
        ("Apparel","Sweaters"): (40,120),
        ("Apparel","Jackets"): (80,250),
        ("Apparel","Skirts"): (25,75),
        ("Apparel","Leggings"): (15,40),
        ("Apparel","Shorts"): (20,50),
        ("Footwear","Sneakers"): (60,200),
    }
    lo, hi = base.get((mc, at), (20,80))
    import random
    random.seed(hash(mc+at))
    return round(random.uniform(lo, hi), 2)

def find_dataset_bucket(stack_name):
    cf = boto3.client("cloudformation")
    resp = cf.describe_stacks(StackName=stack_name)
    for out in resp["Stacks"][0].get("Outputs", []):
        if out["OutputKey"] == "DatasetBucketName":
            return out["OutputValue"]
    raise RuntimeError("DatasetBucketName not found in stack outputs")

def main():
    if len(sys.argv) == 2:
        stack = sys.argv[1]
    else:
        stack = input("Enter your CloudFormation stack name: ").strip()
    if not stack:
        print("Stack name required"); return
    bucket = find_dataset_bucket(stack)
    print(f":white_check_mark: Using dataset bucket: {bucket}")
    if not os.path.isdir(LOCAL_IMAGES_DIR):
        print(f":x: Not found: {LOCAL_IMAGES_DIR}")
        return
    images = [f for f in os.listdir(LOCAL_IMAGES_DIR)
              if os.path.splitext(f)[1].lower() in ALLOWED_EXT]
    if not images:
        print(":x: No images found in datasets/small-fashion-dataset/images/")
        return
    print(f":camera_with_flash: Found {len(images)} images. Building CSV/JSON…")
    rows = []
    for i, fname in enumerate(sorted(images), start=1):
        fn, ext = os.path.splitext(fname)
        mc, sc, at = infer_article(fn)
        color = infer_color(fn)
        gender = infer_gender(fn)
        price = price_for(mc, at)
        display = generate_enhanced_display_name(fn, color, at)  
        
        print(f"  Processing: {fname} -> {display}")  # Debug output
        
        rows.append({
            "id": i,
            "gender": gender,
            "masterCategory": mc,
            "subCategory": sc,
            "articleType": at,
            "baseColour": color,
            "season": "All",
            "usage": "Casual",
            "year": 2025,
            "productDisplayName": display,
            "price": price,
            "image_url": f"images/{fname}",
        })

    # Upload images
    s3 = boto3.client("s3")
    uploaded = 0
    for fname in images:
        src = os.path.join(LOCAL_IMAGES_DIR, fname)
        key = f"images/{fname}"
        ct = "image/jpeg" if fname.lower().endswith((".jpg",".jpeg")) else "image/png"
        print(f"  :arrow_up: {key}")
        s3.upload_file(src, bucket, key, ExtraArgs={"ContentType": ct})
        uploaded += 1
    print(f":white_check_mark: Uploaded {uploaded} images")
    
    # CSV and JSON upload code stays the same...
    fieldnames = ["id","gender","masterCategory","subCategory","articleType",
                  "baseColour","season","usage","year","productDisplayName",
                  "price","image_url"]
    csv_buf = StringIO()
    wr = csv.DictWriter(csv_buf, fieldnames=fieldnames)
    wr.writeheader()
    for r in rows: wr.writerow(r)
    s3.put_object(Bucket=bucket, Key="fashion_dataset.csv",
                  Body=csv_buf.getvalue(), ContentType="text/csv")
    
    s3.put_object(Bucket=bucket, Key="fashion_dataset.json",
                  Body=json.dumps(rows, indent=2), ContentType="application/json")
    
    print("\n:tada: Mini dataset ready. Now run data ingestion!")

if __name__ == "__main__":
    main()
