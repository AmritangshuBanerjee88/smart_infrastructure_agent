# src/agents/state.py
"""
State schema for the LangGraph agent system.

This module defines the state that flows through the agent graph.
The state is a TypedDict that contains all information needed for
the conversation and infrastructure request processing.

Key Design Decisions:
- Use TypedDict for type safety and IDE support
- Store full conversation history for context
- Track the current step in the workflow
- Store gathered requirements and search results
- Store execution results (branch, PR, etc.)
"""

from typing import TypedDict, List, Optional, Literal, Annotated
from dataclasses import dataclass, field
import operator


# Define the possible workflow steps
WorkflowStep = Literal[
    "greeting",           # Initial greeting
    "gathering_info",     # Collecting project details
    "searching",          # Searching for templates
    "confirming",         # Showing plan and asking for confirmation
    "executing",          # Creating branch, files, PR
    "completed",          # Successfully completed
    "cancelled",          # User cancelled
    "error"               # An error occurred
]


class Message(TypedDict):
    """A single message in the conversation."""
    role: str  # "user", "assistant", "system"
    content: str


class TemplateInfo(TypedDict):
    """Information about a found template."""
    project_name: str
    resource_type: str
    file_path: str
    content: str


class AgentState(TypedDict):
    """
    The state that flows through the LangGraph agent system.
    
    This state is passed between nodes and updated as the conversation
    progresses. Each node can read from and write to this state.
    
    Attributes:
        messages: Full conversation history
        current_step: Current step in the workflow
        
        # Gathered requirements
        project_name: Name of the project to create
        environment: Target environment (Dev/QA/Prod)
        resource_types: List of requested resource types
        region: Azure region (defaults to northeurope)
        
        # Search results
        source_project: Project used as template source
        templates: List of templates found
        files_to_create: List of files that will be created
        
        # Execution results
        branch_name: Created branch name
        branch_url: URL to the branch
        pr_number: Pull request number
        pr_url: URL to the pull request
        
        # Error handling
        error_message: Error message if something went wrong
        
        # Session tracking
        session_id: Database session ID
    """
    
    # Conversation
    messages: Annotated[List[Message], operator.add]  # Accumulates messages
    current_step: WorkflowStep
    
    # Gathered requirements
    project_name: Optional[str]
    environment: Optional[str]
    resource_types: Optional[List[str]]
    region: Optional[str]
    
    # Search results
    source_project: Optional[str]
    templates: Optional[List[TemplateInfo]]
    files_to_create: Optional[List[str]]
    
    # Execution results
    branch_name: Optional[str]
    branch_url: Optional[str]
    pr_number: Optional[str]
    pr_url: Optional[str]
    
    # Error handling
    error_message: Optional[str]
    
    # Session tracking
    session_id: Optional[str]


def create_initial_state(session_id: Optional[str] = None) -> AgentState:
    """
    Create a fresh initial state for a new conversation.
    
    Args:
        session_id: Optional database session ID
    
    Returns:
        A new AgentState with default values
    """
    return AgentState(
        messages=[],
        current_step="greeting",
        project_name=None,
        environment=None,
        resource_types=None,
        region="northeurope",
        source_project=None,
        templates=None,
        files_to_create=None,
        branch_name=None,
        branch_url=None,
        pr_number=None,
        pr_url=None,
        error_message=None,
        session_id=session_id
    )


def get_conversation_history(state: AgentState) -> str:
    """
    Format the conversation history as a string for LLM context.
    
    Args:
        state: Current agent state
    
    Returns:
        Formatted conversation history
    """
    if not state.get("messages"):
        return ""
    
    lines = []
    for msg in state["messages"]:
        role = msg["role"].upper()
        content = msg["content"]
        lines.append(f"{role}: {content}")
    
    return "\n".join(lines)


def get_gathered_info_summary(state: AgentState) -> str:
    """
    Get a summary of what information has been gathered.
    
    Args:
        state: Current agent state
    
    Returns:
        Summary string of gathered information
    """
    parts = []
    
    if state.get("project_name"):
        parts.append(f"Project Name: {state['project_name']}")
    
    if state.get("environment"):
        parts.append(f"Environment: {state['environment']}")
    
    if state.get("resource_types"):
        parts.append(f"Resources: {', '.join(state['resource_types'])}")
    
    if state.get("region"):
        parts.append(f"Region: {state['region']}")
    
    return "\n".join(parts) if parts else "No information gathered yet."
