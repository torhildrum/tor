"""
FastAPI Backend for Portfolio Tracker
Main application entry point
"""
import logging
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from . import models
from .database import engine, get_db
from .routers import auth, portfolios, holdings, analytics

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create database tables
models.Base.metadata.create_all(bind=engine)

# Initialize FastAPI app
app = FastAPI(
    title="Portfolio Tracker API",
    description="Professional bond and diversified portfolio tracking API",
    version="1.0.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8501", "http://localhost:3000"],  # Streamlit, React
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth.router, prefix="/api/v1", tags=["auth"])
app.include_router(portfolios.router, prefix="/api/v1", tags=["portfolios"])
app.include_router(holdings.router, prefix="/api/v1", tags=["holdings"])
app.include_router(analytics.router, prefix="/api/v1", tags=["analytics"])

# Health check
@app.get("/health")
def health_check():
    return {"status": "ok", "version": "1.0.0"}

# Root
@app.get("/")
def root():
    return {"message": "Portfolio Tracker API", "docs": "/docs"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
