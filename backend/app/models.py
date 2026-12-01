from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from .database import Base

class Notebook(Base):
    __tablename__ = "notebooks"
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(180), nullable=False, default="Untitled notebook")
    description = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    sources = relationship("Source", back_populates="notebook", cascade="all, delete-orphan")
    artifacts = relationship("Artifact", back_populates="notebook", cascade="all, delete-orphan")

class Source(Base):
    __tablename__ = "sources"
    id = Column(Integer, primary_key=True, index=True)
    notebook_id = Column(Integer, ForeignKey("notebooks.id"), nullable=False, index=True)
    name = Column(String(300), nullable=False)
    kind = Column(String(30), default="file")
    url = Column(Text, nullable=True)
    content = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    notebook = relationship("Notebook", back_populates="sources")

class Artifact(Base):
    __tablename__ = "artifacts"
    id = Column(Integer, primary_key=True, index=True)
    notebook_id = Column(Integer, ForeignKey("notebooks.id"), nullable=False, index=True)
    kind = Column(String(50), nullable=False)
    title = Column(String(300), nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    notebook = relationship("Notebook", back_populates="artifacts")
