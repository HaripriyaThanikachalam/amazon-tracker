import httpx
import os
from dotenv import load_dotenv
import re

load_dotenv()
API_KEY = os.getenv("SCRAPINGDOG_API_KEY")

async def get_amazon_ae_price(asin: str):
    if not API_KEY:
        print("❌ No SCRAPINGDOG_API_KEY in .env file")
        return {"price": 0, "title": "No API Key", "in_stock": False}
    
    async with httpx.AsyncClient(timeout=30.0) as client:
        url = "https://api.scrapingdog.com/amazon/product"
        params = {"api_key": API_KEY, "domain": "ae", "asin": asin}
        try:
            resp = await client.get(url, params=params)
            data = resp.json()
            
            print(f"[dog] Raw ScrapingDog response: {data}")  # DEBUG
            
            # FIX: Parse price properly from ScrapingDog response
            price_str = data.get("price", "")
            title = data.get("title", f"ASIN {asin}")
            
            # Extract numeric price (handles "299.00 AED", "$299.00", etc.)
            price_match = re.search(r'(\d+(?:\.\d+)?)', str(price_str))
            price = float(price_match.group(1)) if price_match else 0.0
            
            print(f"[dog] Parsed price: '{price_str}' → {price}")  # DEBUG
            
            return {
                "price": price,
                "title": title,
                "in_stock": data.get("availability_status") == "In Stock"
            }
        except Exception as e:
            print(f"[dog] Error fetching {asin}: {e}")
            return {"price": 0, "title": f"Error: {str(e)}", "in_stock": False}