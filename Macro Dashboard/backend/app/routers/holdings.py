"""
Holdings router: CRUD operations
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

def get_user_portfolio(portfolio_id: str, current_user: models.User, db: Session) -> models.Portfolio:
    """Get portfolio owned by current user"""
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

# ===== Endpoints =====
@router.get("/portfolios/{portfolio_id}/holdings", response_model=List[schemas.HoldingResponse])
def list_holdings(
    portfolio_id: str,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List all holdings in a portfolio"""
    portfolio = get_user_portfolio(portfolio_id, current_user, db)
    holdings = db.query(models.Holding).filter(models.Holding.portfolio_id == portfolio.id).all()
    return holdings

@router.post("/portfolios/{portfolio_id}/holdings", response_model=schemas.HoldingResponse, status_code=201)
def create_holding(
    portfolio_id: str,
    holding: schemas.HoldingCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Add a holding to portfolio"""
    portfolio = get_user_portfolio(portfolio_id, current_user, db)
    
    # Create holding
    db_holding = models.Holding(
        portfolio_id=portfolio.id,
        ticker=holding.ticker.upper(),
        shares=holding.shares,
        asset_class=holding.asset_class,
        cost_basis_total=holding.cost_basis_total,
        cost_basis_per_share=holding.cost_basis_per_share,
        purchase_date=holding.purchase_date
    )
    db.add(db_holding)
    db.commit()
    db.refresh(db_holding)
    logger.info(f"Holding created: {db_holding.ticker} x{db_holding.shares} in portfolio {portfolio_id}")
    return db_holding

@router.get("/portfolios/{portfolio_id}/holdings/{holding_id}", response_model=schemas.HoldingResponse)
def get_holding(
    portfolio_id: str,
    holding_id: str,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get holding details"""
    portfolio = get_user_portfolio(portfolio_id, current_user, db)
    
    holding = db.query(models.Holding).filter(
        models.Holding.id == holding_id,
        models.Holding.portfolio_id == portfolio.id
    ).first()
    
    if not holding:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Holding not found"
        )
    return holding

@router.put("/portfolios/{portfolio_id}/holdings/{holding_id}", response_model=schemas.HoldingResponse)
def update_holding(
    portfolio_id: str,
    holding_id: str,
    update_data: schemas.HoldingUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update holding"""
    portfolio = get_user_portfolio(portfolio_id, current_user, db)
    
    holding = db.query(models.Holding).filter(
        models.Holding.id == holding_id,
        models.Holding.portfolio_id == portfolio.id
    ).first()
    
    if not holding:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Holding not found"
        )
    
    # Update fields
    if update_data.shares is not None:
        holding.shares = update_data.shares
    if update_data.asset_class is not None:
        holding.asset_class = update_data.asset_class
    if update_data.cost_basis_total is not None:
        holding.cost_basis_total = update_data.cost_basis_total
    if update_data.cost_basis_per_share is not None:
        holding.cost_basis_per_share = update_data.cost_basis_per_share
    if update_data.purchase_date is not None:
        holding.purchase_date = update_data.purchase_date
    
    db.commit()
    db.refresh(holding)
    logger.info(f"Holding updated: {holding_id}")
    return holding

@router.delete("/portfolios/{portfolio_id}/holdings/{holding_id}", status_code=204)
def delete_holding(
    portfolio_id: str,
    holding_id: str,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Remove holding from portfolio"""
    portfolio = get_user_portfolio(portfolio_id, current_user, db)
    
    holding = db.query(models.Holding).filter(
        models.Holding.id == holding_id,
        models.Holding.portfolio_id == portfolio.id
    ).first()
    
    if not holding:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Holding not found"
        )
    
    db.delete(holding)
    db.commit()
    logger.info(f"Holding deleted: {holding_id}")
