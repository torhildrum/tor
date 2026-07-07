"""
SQLAlchemy ORM models
"""
import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, Float, DateTime, ForeignKey, Numeric, Date, Text
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID

from .database import Base

class User(Base):
    __tablename__ = "users"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    portfolios = relationship("Portfolio", back_populates="user", cascade="all, delete-orphan")
    
    def __repr__(self):
        return f"<User {self.email}>"

class Portfolio(Base):
    __tablename__ = "portfolios"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    benchmark_ticker = Column(String(10), default="^GSPC")  # S&P 500 default
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    user = relationship("User", back_populates="portfolios")
    holdings = relationship("Holding", back_populates="portfolio", cascade="all, delete-orphan")
    dividends = relationship("Dividend", back_populates="portfolio", cascade="all, delete-orphan")
    
    def __repr__(self):
        return f"<Portfolio {self.name} ({self.id})>"

class Holding(Base):
    __tablename__ = "holdings"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    portfolio_id = Column(UUID(as_uuid=True), ForeignKey("portfolios.id"), nullable=False, index=True)
    ticker = Column(String(10), nullable=False)
    shares = Column(Numeric(18, 4), nullable=False)
    asset_class = Column(String(50), default="Equities")  # Equities, Fixed Income, Real Estate, etc.
    cost_basis_total = Column(Numeric(18, 2), nullable=True)
    cost_basis_per_share = Column(Numeric(18, 2), nullable=True)
    purchase_date = Column(Date, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    portfolio = relationship("Portfolio", back_populates="holdings")
    tax_lots = relationship("TaxLot", back_populates="holding", cascade="all, delete-orphan")
    
    def __repr__(self):
        return f"<Holding {self.ticker} x{self.shares}>"

class TaxLot(Base):
    __tablename__ = "tax_lots"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    holding_id = Column(UUID(as_uuid=True), ForeignKey("holdings.id"), nullable=False, index=True)
    shares = Column(Numeric(18, 4), nullable=False)
    cost_per_share = Column(Numeric(18, 2), nullable=False)
    purchase_date = Column(Date, nullable=False)
    lot_sequence = Column(Integer, nullable=True)  # For FIFO tracking
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    holding = relationship("Holding", back_populates="tax_lots")
    
    def __repr__(self):
        return f"<TaxLot {self.shares} @ ${self.cost_per_share}>"

class Dividend(Base):
    __tablename__ = "dividends"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    portfolio_id = Column(UUID(as_uuid=True), ForeignKey("portfolios.id"), nullable=False, index=True)
    ticker = Column(String(10), nullable=False, index=True)
    ex_date = Column(Date, nullable=False)
    payment_date = Column(Date, nullable=False)
    amount_per_share = Column(Numeric(18, 4), nullable=False)
    total_amount = Column(Numeric(18, 2), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    portfolio = relationship("Portfolio", back_populates="dividends")
    
    def __repr__(self):
        return f"<Dividend {self.ticker} ${self.total_amount}>"
