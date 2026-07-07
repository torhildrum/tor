"""
Pydantic schemas for request/response validation
"""
from typing import Optional, List
from datetime import date, datetime
from decimal import Decimal
from pydantic import BaseModel, Field, EmailStr
from uuid import UUID

# ===== User Schemas =====
class UserBase(BaseModel):
    email: EmailStr

class UserCreate(UserBase):
    password: str = Field(..., min_length=8)

class UserResponse(UserBase):
    id: UUID
    created_at: datetime
    
    class Config:
        from_attributes = True

# ===== Auth Schemas =====
class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"

class TokenData(BaseModel):
    email: str

# ===== Portfolio Schemas =====
class PortfolioBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    benchmark_ticker: str = Field(default="^GSPC")

class PortfolioCreate(PortfolioBase):
    pass

class PortfolioUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    benchmark_ticker: Optional[str] = None

class PortfolioResponse(PortfolioBase):
    id: UUID
    user_id: UUID
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True

# ===== Holding Schemas =====
class TaxLotBase(BaseModel):
    shares: Decimal
    cost_per_share: Decimal
    purchase_date: date

class TaxLotCreate(TaxLotBase):
    pass

class TaxLotResponse(TaxLotBase):
    id: UUID
    holding_id: UUID
    lot_sequence: Optional[int]
    created_at: datetime
    
    class Config:
        from_attributes = True

class HoldingBase(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=10)
    shares: Decimal = Field(..., gt=0)
    asset_class: str = Field(default="Equities")
    cost_basis_total: Optional[Decimal] = None
    cost_basis_per_share: Optional[Decimal] = None
    purchase_date: Optional[date] = None

class HoldingCreate(HoldingBase):
    pass

class HoldingUpdate(BaseModel):
    shares: Optional[Decimal] = None
    asset_class: Optional[str] = None
    cost_basis_total: Optional[Decimal] = None
    cost_basis_per_share: Optional[Decimal] = None
    purchase_date: Optional[date] = None

class HoldingResponse(HoldingBase):
    id: UUID
    portfolio_id: UUID
    created_at: datetime
    updated_at: datetime
    tax_lots: List[TaxLotResponse] = []
    
    class Config:
        from_attributes = True

# ===== Dividend Schemas =====
class DividendBase(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=10)
    ex_date: date
    payment_date: date
    amount_per_share: Decimal
    total_amount: Decimal

class DividendCreate(DividendBase):
    pass

class DividendResponse(DividendBase):
    id: UUID
    portfolio_id: UUID
    created_at: datetime
    
    class Config:
        from_attributes = True

# ===== Analytics Schemas =====
class AllocationResponse(BaseModel):
    ticker: str
    asset_class: str
    shares: Decimal
    price_usd: Decimal
    value_nok: Decimal
    current_pct: float
    target_pct: float
    monthly_dividend_nok: Decimal

class PerformanceResponse(BaseModel):
    period: str  # "1mo", "3mo", "6mo", "1yr", "3yr", "ytd"
    portfolio_return: float
    benchmark_return: float
    outperformance: float
    sharpe_ratio: Optional[float] = None
