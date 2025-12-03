# src/api/__init__.py
"""
API module for Infra-Agent MVP.

This module provides the FastAPI backend.

Usage:
    # Run with uvicorn
    uvicorn src.api.main:app --reload
    
    # Or use the run script
    python run_api.py
"""

from src.api.main import app
from src.api.session_manager import SessionManager, get_session_manager

__all__ = [
    "app",
    "SessionManager",
    "get_session_manager"
]