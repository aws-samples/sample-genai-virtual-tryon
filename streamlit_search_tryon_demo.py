#!/usr/bin/env python3
"""
Streamlit Demo: Text Search + Virtual Try-On Integration
"""

import streamlit as st
import json
import boto3
import base64
from PIL import Image
import io
from search_tryon_integration import SearchTryOnIntegration

# Page config
st.set_page_config(
    page_title="Fashion Search + Virtual Try-On",
    page_icon="👗",
    layout="wide"
)

# Initialize session state
if 'search_results' not in st.session_state:
    st.session_state.search_results = []
if 'user_photo' not in st.session_state:
    st.session_state.user_photo = None

def image_to_base64(image):
    """Convert PIL image to base64 string"""
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return base64.b64encode(buffer.getvalue()).decode()

def main():
    st.title("👗 Fashion Search + Virtual Try-On")
    st.markdown("Search for fashion items and try them on virtually!")
    
    # Sidebar for user photo upload
    with st.sidebar:
        st.header("📸 Your Photo")
        uploaded_photo = st.file_uploader(
            "Upload your photo for virtual try-on",
            type=['jpg', 'jpeg', 'png'],
            help="Upload a clear photo of yourself for the best try-on results"
        )
        
        if uploaded_photo:
            image = Image.open(uploaded_photo)
            st.image(image, caption="Your photo", width=200)
            st.session_state.user_photo = image_to_base64(image)
            st.success("✅ Photo uploaded!")
        else:
            st.info("Upload your photo to enable virtual try-on")
    
    # Main search interface
    col1, col2 = st.columns([2, 1])
    
    with col1:
        st.header("🔍 Search Fashion Items")
        
        # Search input
        search_query = st.text_input(
            "What are you looking for?",
            placeholder="e.g., 'blue dress under $100', 'red jacket', 'black jeans'",
            help="Try specific queries like 'affordable blue shirts' or 'luxury dresses over $200'"
        )
        
        # Search buttons
        if st.button("Search", type="primary") and search_query:
            with st.spinner("Searching for items..."):
                try:
                    # Mock search results (replace with actual API call)
                    mock_results = [
                        {
                            "id": "1",
                            "product_name": "Blue Floral Maxi Dress",
                            "price": 89,
                            "color": "Blue",
                            "article_type": "Dresses",
                            "description": "Elegant blue floral maxi dress perfect for summer",
                            "image_path": "ladies_blue_floral_vneck_maxi_Dress_032.png",
                            "image_url": "https://example.com/image1.jpg",
                            "can_try_on": True,
                            "dataset_filename": "ladies_blue_floral_vneck_maxi_Dress_032.png" # nosec - not an API key
                        },
                        {
                            "id": "2", 
                            "product_name": "Blue Long Sleeve Elegant Dress",
                            "price": 95,
                            "color": "Blue",
                            "article_type": "Dresses",
                            "description": "Sophisticated blue dress with long sleeves",
                            "image_path": "ladies_blue_long_elegant_Dress_029.png",
                            "image_url": "https://example.com/image2.jpg",
                            "can_try_on": True,
                            "dataset_filename": "ladies_blue_long_elegant_Dress_029.png"
                        }
                    ]
                    
                    st.session_state.search_results = mock_results
                    st.success(f"Found {len(mock_results)} items!")
                    
                except Exception as e:
                    st.error(f"Search failed: {str(e)}")
    
    with col2:
        st.header("📊 Search Tips")
        st.markdown("""
        **Try these searches:**
        - "blue dress under $100"
        - "red jacket for women"
        - "affordable black jeans"
        - "luxury evening dress"
        - "casual t-shirt"
        """)
    
    # Display search results
    if st.session_state.search_results:
        st.header("🛍️ Search Results")
        
        for item in st.session_state.search_results:
            with st.container():
                col1, col2, col3 = st.columns([1, 2, 1])
                
                with col1:
                    # Placeholder image (replace with actual image URL)
                    st.image("https://via.placeholder.com/150x200/4285f4/ffffff?text=Fashion+Item", 
                            width=150)
                
                with col2:
                    st.subheader(item['product_name'])
                    st.write(f"**Price:** ${item['price']}")
                    st.write(f"**Color:** {item['color']}")
                    st.write(f"**Type:** {item['article_type']}")
                    st.write(f"**Description:** {item['description']}")
                
                with col3:
                    if item['can_try_on']:
                        if st.session_state.user_photo:
                            if st.button(f"👗 Try On", key=f"tryon_{item['id']}"):
                                try_on_item(item)
                        else:
                            st.button(f"👗 Try On", disabled=True, 
                                    help="Upload your photo first")
                            st.caption("📸 Photo needed")
                    else:
                        st.caption("❌ Try-on not available")
                
                st.divider()

def try_on_item(item):
    """Perform virtual try-on for selected item"""
    st.info(f"Trying on {item['product_name']}...")
    
    with st.spinner("Processing virtual try-on..."):
        try:
            # Mock try-on result (replace with actual API call)
            st.success("✅ Virtual try-on completed!")
            
            # Create a modal-like display for the result
            with st.expander(f"👗 Try-On Result: {item['product_name']}", expanded=True):
                col1, col2 = st.columns(2)
                
                with col1:
                    st.subheader("Original Photo")
                    st.image("https://via.placeholder.com/300x400/cccccc/333333?text=Your+Photo", 
                            width=300)
                
                with col2:
                    st.subheader("Try-On Result")
                    st.image("https://via.placeholder.com/300x400/4285f4/ffffff?text=Try-On+Result", 
                            width=300)
                
                st.markdown("---")
                col1, col2, col3 = st.columns(3)
                
                with col1:
                    if st.button("💾 Save Result"):
                        st.success("Result saved!")
                
                with col2:
                    if st.button("🔄 Try Another"):
                        st.rerun()
                
                with col3:
                    if st.button("🛒 Add to Cart"):
                        st.success("Added to cart!")
                        
        except Exception as e:
            st.error(f"Try-on failed: {str(e)}")

# Integration instructions
def show_integration_info():
    st.header("🔧 Integration Guide")
    
    with st.expander("How to integrate with your Lambda functions"):
        st.code("""
# 1. Configure your Lambda function names
integration = SearchTryOnIntegration(
    search_lambda_name="your-text-search-function",
    tryon_lambda_name="your-virtual-tryon-function"
)

# 2. Search for items
items = integration.search_and_display_with_tryon("blue dress")

# 3. Try on selected item
result = integration.try_on_item(
    dataset_key="ladies_blue_dress.png",
    person_image_base64=user_photo_base64
)
        """, language="python")
    
    with st.expander("Frontend JavaScript integration"):
        st.code("""
// Add try-on buttons to search results
function addTryOnButtons(searchResults) {
    searchResults.forEach(item => {
        if (item.can_try_on) {
            const button = document.createElement('button');
            button.textContent = '👗 Try This On';
            button.onclick = () => triggerVirtualTryOn(item.dataset_filename, item.product_name);
            // Add button to your UI
        }
    });
}

// Trigger virtual try-on
async function triggerVirtualTryOn(datasetKey, itemName) {
    const userPhoto = await getUserPhoto();
    const response = await fetch('/api/virtual-tryon', {
        method: 'POST',
        body: JSON.stringify({
            person_image: userPhoto,
            clothing_dataset_key: datasetKey
        })
    });
    const result = await response.json();
    displayTryOnResult(result.processed_image_url);
}
        """, language="javascript")

if __name__ == "__main__":
    main()
    
    # Show integration info at the bottom
    st.markdown("---")
    show_integration_info()