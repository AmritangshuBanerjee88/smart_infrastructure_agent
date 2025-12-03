# src/agents/orchestrator.py
"""
LangGraph Orchestrator for the Infrastructure Agent.

This module defines the main agent graph that orchestrates the
conversation flow between different nodes.

The graph follows this flow:
1. Greeting -> (wait for user input)
2. Gather Info -> (loop until complete) -> Search Templates
3. Search Templates -> (wait for user confirmation)
4. Confirm -> Execute (if confirmed) or Gather Info (if modify) or End (if cancelled)
5. Execute -> Complete

IMPORTANT: This is a "chat-style" graph where each node processes
and then waits for the next user input, rather than running the
entire flow at once.
"""

from typing import Dict, Any, Optional, List
from langgraph.graph import StateGraph, END

from src.agents.state import AgentState, create_initial_state, Message
from src.agents.nodes import (
    greeting_node,
    gather_info_node,
    search_templates_node,
    confirm_node,
    execute_node,
    error_node,
)
from src.utils.logging import get_logger

logger = get_logger(__name__)


class InfraAgent:
    """
    High-level interface for the Infrastructure Agent.
    
    This class manages the conversation state and routes messages
    to the appropriate handler based on the current workflow step.
    
    Instead of using a complex LangGraph with many edges, we use
    a simpler approach where each step is handled explicitly.
    This makes the flow easier to understand and debug.
    
    Usage:
        agent = InfraAgent()
        
        # Start a new conversation
        response = agent.start()
        print(response)
        
        # Continue the conversation
        response = agent.chat("I need infrastructure for my ML project")
        print(response)
    """
    
    def __init__(self, session_id: Optional[str] = None):
        """Initialize the agent."""
        self.state: AgentState = create_initial_state(session_id)
        logger.info("InfraAgent initialized")
    
    def start(self, session_id: Optional[str] = None) -> str:
        """
        Start a new conversation.
        
        Args:
            session_id: Optional session ID for tracking
        
        Returns:
            The greeting message
        """
        logger.info("Starting new conversation")
        
        # Create fresh state
        self.state = create_initial_state(session_id)
        
        # Run greeting node
        result = greeting_node(self.state)
        self._update_state(result)
        
        # Return the last assistant message
        return self._get_last_assistant_message()
    
    def chat(self, user_message: str) -> str:
        """
        Process a user message and return the response.
        
        Args:
            user_message: The user's message
        
        Returns:
            The agent's response
        """
        logger.info(f"Processing user message: {user_message[:50]}...")
        
        # Add user message to state
        new_message: Message = {"role": "user", "content": user_message}
        self.state["messages"] = list(self.state.get("messages", [])) + [new_message]
        
        # Get current step
        current_step = self.state.get("current_step", "gathering_info")
        logger.info(f"Current step: {current_step}")
        
        # Route to appropriate handler based on current step
        if current_step == "greeting":
            # After greeting, move to gathering info
            result = gather_info_node(self.state)
            
        elif current_step == "gathering_info":
            # Process info gathering
            result = gather_info_node(self.state)
            
            # Check if we should move to search
            if result.get("current_step") == "searching":
                self._update_state(result)
                result = search_templates_node(self.state)
            
        elif current_step == "searching":
            # This shouldn't happen often, but handle it
            result = search_templates_node(self.state)
            
        elif current_step == "confirming":
            # Process confirmation
            result = confirm_node(self.state)
            
            # If confirmed, execute
            if result.get("current_step") == "executing":
                self._update_state(result)
                result = execute_node(self.state)
                
        elif current_step in ["completed", "cancelled"]:
            # Conversation is over, offer to start fresh
            result = {
                "messages": [{
                    "role": "assistant", 
                    "content": "Would you like to create another infrastructure request? Just let me know what you need!"
                }],
                "current_step": "gathering_info"
            }
            # Reset some state for new request
            self.state["project_name"] = None
            self.state["environment"] = None
            self.state["resource_types"] = None
            self.state["templates"] = None
            
        elif current_step == "error":
            # After error, offer to start fresh
            result = {
                "messages": [{
                    "role": "assistant",
                    "content": "Let's try again. What infrastructure would you like to create?"
                }],
                "current_step": "gathering_info"
            }
            
        else:
            # Default: go to gathering info
            result = gather_info_node(self.state)
        
        # Update state with result
        self._update_state(result)
        
        return self._get_last_assistant_message()
    
    def _update_state(self, result: Dict[str, Any]) -> None:
        """Update state with results from a node."""
        if result.get("messages"):
            # Append new messages
            current_messages = list(self.state.get("messages", []))
            new_messages = result["messages"]
            self.state["messages"] = current_messages + new_messages
        
        # Update other fields
        for key, value in result.items():
            if key != "messages" and value is not None:
                self.state[key] = value
    
    def _get_last_assistant_message(self) -> str:
        """Get the last assistant message from state."""
        messages = self.state.get("messages", [])
        for msg in reversed(messages):
            if msg.get("role") == "assistant":
                return msg.get("content", "")
        return ""
    
    def get_state(self) -> AgentState:
        """Get the current state (for debugging/persistence)."""
        return self.state
    
    def set_state(self, state: AgentState) -> None:
        """Set the state (for restoring from persistence)."""
        self.state = state
    
    def get_current_step(self) -> str:
        """Get the current workflow step."""
        return self.state.get("current_step", "unknown")
    
    def get_gathered_info(self) -> Dict[str, Any]:
        """Get the information gathered so far."""
        return {
            "project_name": self.state.get("project_name"),
            "environment": self.state.get("environment"),
            "resource_types": self.state.get("resource_types"),
            "region": self.state.get("region"),
        }
    
    def reset(self) -> str:
        """Reset the conversation and start fresh."""
        session_id = self.state.get("session_id")
        return self.start(session_id)


# Store agent instances by session
_agent_instances: Dict[str, InfraAgent] = {}


def get_agent(session_id: Optional[str] = None) -> InfraAgent:
    """
    Get or create an InfraAgent instance.
    
    If session_id is provided, returns the existing agent for that session
    or creates a new one. If no session_id, creates a new agent.
    
    Usage:
        from src.agents.orchestrator import get_agent
        
        agent = get_agent("session-123")
        response = agent.chat("Hello!")
    """
    if session_id is None:
        # Create new agent without session tracking
        return InfraAgent()
    
    if session_id not in _agent_instances:
        _agent_instances[session_id] = InfraAgent(session_id)
    
    return _agent_instances[session_id]


def clear_agent(session_id: str) -> None:
    """Remove an agent instance from the cache."""
    if session_id in _agent_instances:
        del _agent_instances[session_id]


# For backwards compatibility - create a simple graph for visualization
def create_agent_graph() -> StateGraph:
    """
    Create a LangGraph for visualization purposes.
    
    Note: The actual agent uses the InfraAgent class which handles
    the flow more explicitly. This graph is mainly for documentation.
    """
    workflow = StateGraph(AgentState)
    
    # Add nodes
    workflow.add_node("greeting", greeting_node)
    workflow.add_node("gather_info", gather_info_node)
    workflow.add_node("search_templates", search_templates_node)
    workflow.add_node("confirm", confirm_node)
    workflow.add_node("execute", execute_node)
    workflow.add_node("error", error_node)
    
    # Simple linear flow for visualization
    workflow.set_entry_point("greeting")
    workflow.add_edge("greeting", "gather_info")
    workflow.add_edge("gather_info", "search_templates")
    workflow.add_edge("search_templates", "confirm")
    workflow.add_edge("confirm", "execute")
    workflow.add_edge("execute", END)
    workflow.add_edge("error", END)
    
    return workflow