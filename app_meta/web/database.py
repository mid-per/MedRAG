from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Text, ForeignKey, Boolean
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from pathlib import Path
import datetime

DB_PATH = Path(__file__).resolve().parent / "medrag.db"
engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    ask_history = relationship("AskHistory", back_populates="user")
    test_history = relationship("TestHistory", back_populates="user")


class AskHistory(Base):
    __tablename__ = "ask_history"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    question = Column(Text, nullable=False)
    answer = Column(String, nullable=False)
    answer_raw = Column(Text)
    context_used = Column(Boolean)
    best_score = Column(Float)
    keywords = Column(Text)
    sources = Column(Text)  # JSON string
    mermaid_graph = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    user = relationship("User", back_populates="ask_history")


class TestHistory(Base):
    __tablename__ = "test_history"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    total = Column(Integer)
    correct = Column(Integer)
    accuracy = Column(Float)
    results = Column(Text)  # JSON string
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    user = relationship("User", back_populates="test_history")


def init_db():
    Base.metadata.create_all(bind=engine)