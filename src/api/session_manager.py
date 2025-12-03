# src/api/session_manager.py
"""
Session manager for handling chat sessions.

Manages the lifecycle of chat sessions, including:
- Creating new sessions
- Retrieving existing sessions
- Storing session state
"""

import uuid
from typing import Optional, Dict
from datetime import datetime

from src.agents.orchestrator import InfraAgent
from src.agents.state import AgentState
from src.utils.db import get_database
from src.utils.logging import get_logger

logger = get_logger(__name__)


class SessionManager:
    """
    Manages chat sessions and their associated agents.
    
    Each session has:
    - A unique session ID
    - An InfraAgent instance
    - Persistence in SQLite database
    
    Usage:
        manager = SessionManager()
        
        # Create new session
        session_id, greeting = manager.create_session()
        
        # Chat in session
        response = manager.chat(session_id, "Hello!")
        
        # Get session info
        info = manager.get_session(session_id)
    """
    
    def __init__(self):
        """Initialize the session manager."""
        self.agents: Dict[str, InfraAgent] = {}
        self.db = get_database()
        logger.info("SessionManager initialized")
    
    def create_session(self, user_id: Optional[str] = None) -> tuple[str, str]:
        """
        Create a new chat session.
        
        Args:
            user_id: Optional user identifier
        
        Returns:
            Tuple of (session_id, greeting_message)
        """
        # Generate session ID
        session_id = str(uuid.uuid4())
        
        logger.info(f"Creating new session: {session_id}")
        
        # Create database record
        self.db.create_chat_session()
        
        # Create agent
        agent = InfraAgent(session_id)
        self.agents[session_id] = agent
        
        # Get greeting
        greeting = agent.start(session_id)
        
        # Save to database
        self._save_session(session_id)
        
        return session_id, greeting
    
    def chat(self, session_id: str, message: str) -> Optional[str]:
        """
        Send a message in an existing session.
        
        Args:
            session_id: Session ID
            message: User's message
        
        Returns:
            Agent's response, or None if session not found
        """
        # Get or restore agent
        agent = self._get_agent(session_id)
        
        if agent is None:
            logger.warning(f"Session not found: {session_id}")
            return None
        
        # Process message
        response = agent.chat(message)
        
        # Save updated state
        self._save_session(session_id)
        
        return response
    
    def get_session_state(self, session_id: str) -> Optional[AgentState]:
        """
        Get the current state of a session.
        
        Args:
            session_id: Session ID
        
        Returns:
            AgentState or None if not found
        """
        agent = self._get_agent(session_id)
        
        if agent is None:
            return None
        
        return agent.get_state()
    
    def get_session_messages(self, session_id: str) -> Optional[list]:
        """
        Get all messages in a session.
        
        Args:
            session_id: Session ID
        
        Returns:
            List of messages or None if not found
        """
        state = self.get_session_state(session_id)
        
        if state is None:
            return None
        
        return state.get("messages", [])
    
    def reset_session(self, session_id: str) -> Optional[str]:
        """
        Reset a session and start fresh.
        
        Args:
            session_id: Session ID
        
        Returns:
            New greeting message or None if session not found
        """
        agent = self._get_agent(session_id)
        
        if agent is None:
            return None
        
        greeting = agent.reset()
        self._save_session(session_id)
        
        return greeting
    
    def delete_session(self, session_id: str) -> bool:
        """
        Delete a session.
        
        Args:
            session_id: Session ID
        
        Returns:
            True if deleted, False if not found
        """
        if session_id in self.agents:
            del self.agents[session_id]
            logger.info(f"Deleted session: {session_id}")
            return True
        
        return False
    
    def _get_agent(self, session_id: str) -> Optional[InfraAgent]:
        """Get or restore an agent for a session."""
        # Check in-memory cache
        if session_id in self.agents:
            return self.agents[session_id]
        
        # Try to restore from database
        db_session = self.db.get_chat_session(session_id)
        
        if db_session is None:
            return None
        
        # Recreate agent with saved state
        agent = InfraAgent(session_id)
        
        if db_session.agent_state:
            agent.set_state(db_session.agent_state)
        
        if db_session.messages:
            state = agent.get_state()
            state["messages"] = db_session.messages
        
        self.agents[session_id] = agent
        return agent
    
    def _save_session(self, session_id: str) -> None:
        """Save session state to database."""
        agent = self.agents.get(session_id)
        
        if agent is None:
            return
        
        state = agent.get_state()
        
        self.db.update_chat_session(
            session_id=session_id,
            messages=state.get("messages", []),
            agent_state=dict(state),
            status=state.get("current_step", "active")
        )


# Singleton instance
_session_manager: Optional[SessionManager] = None


def get_session_manager() -> SessionManager:
    """
    Get the session manager instance (singleton).
    
    Usage:
        from src.api.session_manager import get_session_manager
        
        manager = get_session_manager()
        session_id, greeting = manager.create_session()
    """
    global _session_manager
    if _session_manager is None:
        _session_manager = SessionManager()
    return _session_manager