"""
Optimized Convertible Bond API Service

FastAPI-based API service for convertible bond analysis strategies.
Optimized for performance and resource-constrained environments (Mac Mini M4).

Key optimizations:
- Web interface (static files)
- No scheduled tasks (manual triggers only)
- Strict concurrency controls (max 3 parallel requests)
- Minimal startup overhead
- Port: 8082
"""
import asyncio
import os
import sys
import warnings
from contextlib import asynccontextmanager
from typing import Optional

# Suppress warnings for cleaner logs
warnings.filterwarnings("ignore")
os.environ["PYTHONWARNINGS"] = "ignore"

from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, FileResponse

# Global concurrency semaphore - limit to 3 concurrent requests
# This prevents resource exhaustion on the Mac Mini M4
CONCURRENCY_SEMAPHORE = asyncio.Semaphore(3)

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan management (no scheduler)"""
    print("🚀 Convertible Bond API Service starting...")
    
    # Initialize database and cache (but no scheduled tasks)
    from app.models.database import init_db
    init_db()
    
    # Optional: warm up cache on startup (can be disabled for faster startup)
    # We'll skip this for now to reduce startup time
    print("✅ Service initialized (scheduler disabled)")
    
    yield
    
    print("🛑 Service shutting down...")

# Create FastAPI app
app = FastAPI(
    title="Convertible Bond API Service",
    description="Optimized API for convertible bond analysis strategies",
    version="2.1.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json"
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 生产环境应限制为特定域名，如 ["https://your-domain.com"]
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files (web interface)
if os.path.exists("static"):
    app.mount("/static", StaticFiles(directory="static", html=True), name="static")

# Concurrency limiting middleware
@app.middleware("http")
async def concurrency_limit_middleware(request: Request, call_next):
    """Limit concurrent requests to prevent resource exhaustion"""
    async with CONCURRENCY_SEMAPHORE:
        try:
            response = await call_next(request)
            return response
        except asyncio.TimeoutError:
            return JSONResponse(
                status_code=503,
                content={"error": "Service unavailable - too many concurrent requests"}
            )
        except Exception as e:
            return JSONResponse(
                status_code=500,
                content={"error": f"Internal server error: {str(e)}"}
            )

# Import routers
try:
    from app.routers import bonds, strategies, reports
    app.include_router(bonds.router, prefix="/api/bonds", tags=["Bond Data"])
    app.include_router(strategies.router, prefix="/api/strategies", tags=["Strategy Analysis"])
    app.include_router(reports.router, prefix="/api/reports", tags=["Report Generation"])
    print("✅ Routers registered successfully")
except ImportError as e:
    print(f"⚠️ Warning: Failed to import routers: {e}")

@app.get("/")
async def root():
    """Root endpoint - web interface"""
    return FileResponse("static/index.html", media_type="text/html")

@app.get("/api")
async def api_info():
    """API information endpoint"""
    return {
        "service": "Convertible Bond API Service",
        "version": "2.1.0",
        "status": "active",
        "description": "Optimized API for convertible bond analysis strategies",
        "endpoints": {
            "docs": "/api/docs",
            "health": "/health",
            "bonds": "/api/bonds/list",
            "strategies": "/api/strategies/dual-low",
            "reports": "/api/reports/daily"
        },
        "concurrency_limit": 3,
        "optimizations": [
            "Web interface (static files)",
            "No scheduled tasks",
            "Strict concurrency controls",
            "Minimal startup overhead"
        ]
    }

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "convertible-bond-api",
        "timestamp": asyncio.get_event_loop().time(),
        "concurrent_requests": 3 - CONCURRENCY_SEMAPHORE._value
    }

@app.get("/api/concurrency")
async def get_concurrency_status():
    """Get current concurrency status"""
    return {
        "max_concurrent": 3,
        "available_slots": CONCURRENCY_SEMAPHORE._value,
        "in_use": 3 - CONCURRENCY_SEMAPHORE._value
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8082,  # Changed from 8080 to avoid conflict with WeChat
        # Reduce worker count for resource-constrained environment
        workers=1,
        # Moderate timeout settings
        timeout_keep_alive=30,
        limit_concurrency=100
    )