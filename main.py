import logging
from fastapi import FastAPI, Form, Request, Depends
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy.future import select
from typing import AsyncGenerator
from models import Base, Product, PriceHistory
from scraping_client import get_amazon_ae_price
from datetime import datetime, timezone

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
logger = logging.getLogger("app_logger")

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

engine = create_async_engine("sqlite+aiosqlite:///tracker.db")
AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session

@app.middleware("http")
async def log_requests(request: Request, call_next):
    logger.info(f"[local] {request.method} {request.url}")
    response = await call_next(request)
    logger.info(f"[local] Response: {response.status_code}")
    return response

@app.on_event("startup")
async def startup():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("[local] ✅ Database ready")

@app.get("/", response_class=HTMLResponse)
async def home(request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Product).where(Product.active == True))
    products = result.scalars().all()

    products_with_price = []
    for p in products:
        data = await get_amazon_ae_price(p.asin)
        products_with_price.append({
            "id": p.id, "asin": p.asin, "title": p.title or data["title"],
            "target_price": p.target_price, "current_price": data["price"]
        })

    return templates.TemplateResponse("index.html", {"request": request, "products": products_with_price})

@app.post("/add-product")
async def add_product(asin: str = Form(...), target_price: float = Form(0), db: AsyncSession = Depends(get_db)):
    data = await get_amazon_ae_price(asin.upper())
    if data["price"] > 0:
        result = await db.execute(select(Product).where(Product.asin == asin.upper()))
        if not result.scalars().first():
            product = Product(asin=asin.upper(), title=data["title"], target_price=target_price)
            db.add(product)
            await db.commit()
        return {"message": f"✅ Added {data['title'][:50]}... (AED {data['price']:.1f})"}
    return {"message": "⚠️ Could not fetch price"}

@app.get("/product/{asin}")
async def product_chart(asin: str, db: AsyncSession = Depends(get_db)):
    # Historical data
    result = await db.execute(
        select(PriceHistory).join(Product).where(Product.asin == asin.upper())
        .order_by(PriceHistory.checked_at)
    )
    history = result.scalars().all()
    
    # Product info
    product_result = await db.execute(select(Product).where(Product.asin == asin.upper()))
    product = product_result.scalars().first()
    
    chart_data = [{"date": h.checked_at.isoformat(), "price": h.price} for h in history]
    
    # Current live price
    data = await get_amazon_ae_price(asin)
    if data["price"] > 0:
        chart_data.append({"date": datetime.now(timezone.utc).isoformat(), "price": data["price"]})
    
    return {
        "chart_data": chart_data, 
        "asin": asin, 
        "target_price": product.target_price if product else None
    }

@app.post("/check-prices")
async def check_all_prices(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Product).where(Product.active == True))
    products = result.scalars().all()
    checked = 0

    for product in products:
        data = await get_amazon_ae_price(product.asin)
        if data["price"] > 0:
            price_history = PriceHistory(
                product_id=product.id, 
                price=data["price"],
                checked_at=datetime.now(timezone.utc)
            )
            db.add(price_history)
            if product.title != data["title"]:
                product.title = data["title"]
            checked += 1

    await db.commit()
    return {"message": f"✅ Updated {checked}/{len(products)} products"}

@app.post("/reset-db")
async def reset_db(db: AsyncSession = Depends(get_db)):
    await db.execute(select(PriceHistory).delete())
    await db.execute(select(Product).delete())
    await db.commit()
    return {"message": "🗑️ Database cleared"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000)