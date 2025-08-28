# mini_dataset_uploader.py
import boto3, os, csv, json, re, sys
from io import StringIO
from botocore.exceptions import ClientError
# ---- CONFIG ----
LOCAL_IMAGES_DIR = os.path.join("datasets", "small-fashion-dataset", "images")
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp"}
COLOR_WORDS = {
    "black","blue","navy","white","red","green","pink",
    "grey","gray","brown","maroon","yellow","purple","beige","cream","orange"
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
    (r"dress",       "Apparel", "Dresses",   "Dresses"),
    (r"jumpsuit",    "Apparel", "Dresses",   "Jumpsuits"),
    (r"\bjeans?\b|denim", "Apparel", "Bottomwear", "Jeans"),
    (r"trousers?|pants?|chinos?", "Apparel", "Bottomwear", "Trousers"),
    (r"shorts?",     "Apparel", "Bottomwear", "Shorts"),
    (r"leggings?",   "Apparel", "Bottomwear", "Leggings"),
    (r"skirt",       "Apparel", "Bottomwear", "Skirts"),
    (r"sneakers?|shoes?|boots?", "Footwear", "Shoes", "Sneakers"),
]
def infer_article(filename_noext):
    name = filename_noext.lower().replace("_"," ").replace("-"," ")
    for pat, mc, sc, at in ARTICLE_RULES:
        if re.search(pat, name):
            return mc, sc, at
    # default
    return "Apparel", "Topwear", "Tops"
def infer_color(filename_noext):
    name = filename_noext.lower()
    for c in COLOR_WORDS:
        if re.search(rf"\b{c}\b", name):
            # normalize Grey vs Gray
            c2 = "Grey" if c == "gray" else c.title()
            return c2
    return "Multi"

def infer_gender(filename_noext):
    name = filename_noext.lower().replace("_", " ").replace("-", " ")
    print(f"  Debug: Checking gender for '{filename_noext}' -> '{name}'")
    
    if re.search(r"men|male|boy", name):
        print(f"    -> Found Men keywords")
        return "Men"
    elif re.search(r"women|woman|female|girl|ladies", name):
        print(f"    -> Found Women keywords")
        return "Women"
    
    print(f"    -> No gender keywords found, defaulting to Unisex")
    return "Unisex"
def price_for(mc, at):
    # very small map; adjust as you like
    base = {
        ("Apparel","Tshirts"): (15,45),
        ("Apparel","Shirts"): (25,80),
        ("Apparel","Jeans"): (40,120),
        ("Apparel","Trousers"): (35,100),
        ("Apparel","Dresses"): (50,150),
        ("Apparel","Tops"): (20,60),
        ("Apparel","Sweaters"): (40,120),
        ("Apparel","Jackets"): (80,250),
        ("Apparel","Skirts"): (25,75),
        ("Apparel","Leggings"): (15,40),
        ("Apparel","Shorts"): (20,50),
        ("Footwear","Sneakers"): (60,200),
    }
    lo, hi = base.get((mc, at), (20,80))
    # deterministic-ish price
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
        display = f"{color} {at}"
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
    # CSV
    fieldnames = ["id","gender","masterCategory","subCategory","articleType",
                  "baseColour","season","usage","year","productDisplayName",
                  "price","image_url"]
    csv_buf = StringIO()
    wr = csv.DictWriter(csv_buf, fieldnames=fieldnames)
    wr.writeheader()
    for r in rows: wr.writerow(r)
    s3.put_object(Bucket=bucket, Key="fashion_dataset.csv",
                  Body=csv_buf.getvalue(), ContentType="text/csv")
    # JSON
    s3.put_object(Bucket=bucket, Key="fashion_dataset.json",
                  Body=json.dumps(rows, indent=2), ContentType="application/json")
    print("\n:tada: Mini dataset ready:")
    print(f"   • s3://{bucket}/fashion_dataset.csv")
    print(f"   • s3://{bucket}/fashion_dataset.json")
    print(f"   • s3://{bucket}/images/<your 10–12 files>")
    print("\nNext:")
    print("1) Invoke DataIngestionFunction (see step 4 below)")
    print("2) Refresh your app and test")
if __name__ == "__main__":
    main()









