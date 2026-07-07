"""
Portfolio router: CRUD operations
"""
from fastapi import APIRouter, Depends, HTTPException, status, Header
from sqlalchemy.orm import Session
from typing import List
import logging

from .. import models, schemas
from ..database import get_db
from ..auth import decode_token

logger = logging.getLogger(__name__)
router = APIRouter()

# ===== Dependencies =====
def get_current_user(authorization: str = Header(None), db: Session = Depends(get_db)) -> models.User:
    """Extract user from JWT token"""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authorization header"
        )
    
    token = authorization.replace("Bearer ", "")
    token_data = decode_token(token)
    if not token_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token"
        )
    
    user = db.query(models.User).filter(models.User.email == token_data.email).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    return user

# ===== Endpoints =====
@router.get("/portfolios", response_model=List[schemas.PortfolioResponse])
def list_portfolios(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """List all portfolios for current user"""
    portfolios = db.query(models.Portfolio).filter(models.Portfolio.user_id == current_user.id).all()
    return portfolios

@router.post("/portfolios", response_model=schemas.PortfolioResponse, status_code=201)
def create_portfolio(
    portfolio: schemas.PortfolioCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a new portfolio"""
    db_portfolio = models.Portfolio(
        user_id=current_user.id,
        name=portfolio.name,
        description=portfolio.description,
        benchmark_ticker=portfolio.benchmark_ticker
    )
    db.add(db_portfolio)
    db.commit()
    db.refresh(db_portfolio)
    logger.info(f"Portfolio created: {db_portfolio.id} for user {current_user.email}")
    return db_portfolio

@router.get("/portfolios/{portfolio_id}", response_model=schemas.PortfolioResponse)
def get_portfolio(
    portfolio_id: str,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get portfolio details"""
    portfolio = db.query(models.Portfolio).filter(
        models.Portfolio.id == portfolio_id,
        models.Portfolio.user_id == current_user.id
    ).first()
    
    if not portfolio:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Portfolio not found"
        )
    return portfolio

@router.put("/portfolios/{portfolio_id}", response_model=schemas.PortfolioResponse)
def update_portfolio(
    portfolio_id: str,
    update_data: schemas.PortfolioUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update portfolio"""
    portfolio = db.query(models.Portfolio).filter(
        models.Portfolio.id == portfolio_id,
        models.Portfolio.user_id == current_user.id
    ).first()
    
    if not portfolio:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Portfolio not found"
        )
    
    # Update fields
    if update_data.name:
        portfolio.name = update_data.name
    if update_data.description is not None:
        portfolio.description = update_data.description
    if update_data.benchmark_ticker:
        portfolio.benchmark_ticker = update_data.benchmark_ticker
    
    db.commit()
    db.refresh(portfolio)
    logger.info(f"Portfolio updated: {portfolio_id}")
    return portfolio

@router.delete("/portfolios/{portfolio_id}", status_code=204)
def delete_portfolio(
    portfolio_id: str,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete portfolio"""
    portfolio = db.query(models.Portfolio).filter(
        models.Portfolio.id == portfolio_id,
        models.Portfolio.user_id == current_user.id
    ).first()
    
    if not portfolio:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Portfolio not found"
        )
    
    db.delete(portfolio)
    db.commit()
    logger.info(f"Portfolio deleted: {portfolio_id}")
