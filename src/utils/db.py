# src/utils/db.py
"""
Database module for Infra-Agent MVP.

Uses SQLite for simplicity. Stores:
- Chat sessions
- Infrastructure requests
- Audit logs
"""

import uuid
from datetime import datetime
from typing import Optional, List, Dict, Any
from pathlib import Path

from sqlalchemy import create_engine, Column, String, Text, DateTime, JSON
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session

from src.utils.config import get_settings

# Create SQLAlchemy base class
Base = declarative_base()


class ChatSession(Base):
    """
    Represents a chat session with a user.
    
    A session tracks the entire conversation from start to finish.
    """
    __tablename__ = "chat_sessions"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    status = Column(String(50), default="active")  # active, completed, cancelled
    
    # Store the full conversation history as JSON
    messages = Column(JSON, default=list)
    
    # Store the current agent state as JSON
    agent_state = Column(JSON, default=dict)


class InfrastructureRequest(Base):
    """
    Represents a completed infrastructure request.
    
    Created when the user confirms and the system executes the request.
    """
    __tablename__ = "infrastructure_requests"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(String(36), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Request details
    project_name = Column(String(255), nullable=False)
    environment = Column(String(50), nullable=False)
    resources = Column(JSON, default=list)  # List of resource types
    
    # Execution results
    branch_name = Column(String(255))
    branch_url = Column(Text)
    pr_number = Column(String(50))
    pr_url = Column(Text)
    files_created = Column(JSON, default=list)
    
    # Status
    status = Column(String(50), default="pending")  # pending, success, failed
    error_message = Column(Text)


class AuditLog(Base):
    """
    Audit log for tracking all actions.
    
    Useful for debugging and compliance.
    """
    __tablename__ = "audit_logs"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    timestamp = Column(DateTime, default=datetime.utcnow)
    session_id = Column(String(36))
    action = Column(String(100), nullable=False)
    details = Column(JSON, default=dict)
    status = Column(String(50))  # success, error
    error_message = Column(Text)


class Database:
    """
    Database manager class.
    
    Provides methods for all database operations.
    
    Usage:
        from src.utils.db import get_database
        
        db = get_database()
        session = db.create_session()
    """
    
    def __init__(self, database_url: Optional[str] = None):
        """Initialize database connection."""
        settings = get_settings()
        self.database_url = database_url or settings.app.database_url
        
        # Ensure data directory exists
        if self.database_url.startswith("sqlite:///"):
            db_path = Path(self.database_url.replace("sqlite:///", ""))
            db_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Create engine
        self.engine = create_engine(
            self.database_url,
            echo=False,  # Set to True for SQL debugging
            connect_args={"check_same_thread": False}  # Needed for SQLite
        )
        
        # Create session factory
        self.SessionLocal = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=self.engine
        )
        
        # Create all tables
        Base.metadata.create_all(bind=self.engine)
    
    def get_session(self) -> Session:
        """Get a new database session."""
        return self.SessionLocal()
    
    # ==================== Chat Session Methods ====================
    
    def create_chat_session(self) -> ChatSession:
        """Create a new chat session."""
        session = self.get_session()
        try:
            chat_session = ChatSession(
                messages=[],
                agent_state={}
            )
            session.add(chat_session)
            session.commit()
            session.refresh(chat_session)
            return chat_session
        finally:
            session.close()
    
    def get_chat_session(self, session_id: str) -> Optional[ChatSession]:
        """Get a chat session by ID."""
        session = self.get_session()
        try:
            return session.query(ChatSession).filter(
                ChatSession.id == session_id
            ).first()
        finally:
            session.close()
    
    def update_chat_session(
        self,
        session_id: str,
        messages: Optional[List[Dict]] = None,
        agent_state: Optional[Dict] = None,
        status: Optional[str] = None
    ) -> Optional[ChatSession]:
        """Update a chat session."""
        session = self.get_session()
        try:
            chat_session = session.query(ChatSession).filter(
                ChatSession.id == session_id
            ).first()
            
            if not chat_session:
                return None
            
            if messages is not None:
                chat_session.messages = messages
            if agent_state is not None:
                chat_session.agent_state = agent_state
            if status is not None:
                chat_session.status = status
            
            chat_session.updated_at = datetime.utcnow()
            session.commit()
            session.refresh(chat_session)
            return chat_session
        finally:
            session.close()
    
    def add_message_to_session(
        self,
        session_id: str,
        role: str,
        content: str
    ) -> Optional[ChatSession]:
        """Add a message to a chat session."""
        session = self.get_session()
        try:
            chat_session = session.query(ChatSession).filter(
                ChatSession.id == session_id
            ).first()
            
            if not chat_session:
                return None
            
            # Get current messages and append new one
            messages = list(chat_session.messages or [])
            messages.append({
                "role": role,
                "content": content,
                "timestamp": datetime.utcnow().isoformat()
            })
            
            chat_session.messages = messages
            chat_session.updated_at = datetime.utcnow()
            session.commit()
            session.refresh(chat_session)
            return chat_session
        finally:
            session.close()
    
    # ==================== Infrastructure Request Methods ====================
    
    def create_infrastructure_request(
        self,
        session_id: str,
        project_name: str,
        environment: str,
        resources: List[str],
        branch_name: Optional[str] = None,
        branch_url: Optional[str] = None,
        pr_number: Optional[str] = None,
        pr_url: Optional[str] = None,
        files_created: Optional[List[str]] = None,
        status: str = "pending"
    ) -> InfrastructureRequest:
        """Create a new infrastructure request record."""
        session = self.get_session()
        try:
            request = InfrastructureRequest(
                session_id=session_id,
                project_name=project_name,
                environment=environment,
                resources=resources,
                branch_name=branch_name,
                branch_url=branch_url,
                pr_number=pr_number,
                pr_url=pr_url,
                files_created=files_created or [],
                status=status
            )
            session.add(request)
            session.commit()
            session.refresh(request)
            return request
        finally:
            session.close()
    
    def get_infrastructure_request(
        self,
        request_id: str
    ) -> Optional[InfrastructureRequest]:
        """Get an infrastructure request by ID."""
        session = self.get_session()
        try:
            return session.query(InfrastructureRequest).filter(
                InfrastructureRequest.id == request_id
            ).first()
        finally:
            session.close()
    
    def update_infrastructure_request(
        self,
        request_id: str,
        **kwargs
    ) -> Optional[InfrastructureRequest]:
        """Update an infrastructure request."""
        session = self.get_session()
        try:
            request = session.query(InfrastructureRequest).filter(
                InfrastructureRequest.id == request_id
            ).first()
            
            if not request:
                return None
            
            for key, value in kwargs.items():
                if hasattr(request, key):
                    setattr(request, key, value)
            
            session.commit()
            session.refresh(request)
            return request
        finally:
            session.close()
    
    # ==================== Audit Log Methods ====================
    
    def log_action(
        self,
        action: str,
        session_id: Optional[str] = None,
        details: Optional[Dict] = None,
        status: str = "success",
        error_message: Optional[str] = None
    ) -> AuditLog:
        """Log an action to the audit log."""
        session = self.get_session()
        try:
            log = AuditLog(
                session_id=session_id,
                action=action,
                details=details or {},
                status=status,
                error_message=error_message
            )
            session.add(log)
            session.commit()
            session.refresh(log)
            return log
        finally:
            session.close()
    
    def get_audit_logs(
        self,
        session_id: Optional[str] = None,
        action: Optional[str] = None,
        limit: int = 100
    ) -> List[AuditLog]:
        """Get audit logs with optional filters."""
        session = self.get_session()
        try:
            query = session.query(AuditLog)
            
            if session_id:
                query = query.filter(AuditLog.session_id == session_id)
            if action:
                query = query.filter(AuditLog.action == action)
            
            return query.order_by(AuditLog.timestamp.desc()).limit(limit).all()
        finally:
            session.close()


# Singleton database instance
_database: Optional[Database] = None


def get_database() -> Database:
    """
    Get the database instance (singleton).
    
    Usage:
        from src.utils.db import get_database
        
        db = get_database()
        session = db.create_session()
    """
    global _database
    if _database is None:
        _database = Database()
    return _database