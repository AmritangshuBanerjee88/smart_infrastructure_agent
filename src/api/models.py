# src/api/models.py
"""
Pydantic models for API request/response validation.

These models define the structure of data flowing in and out of the API,
providing automatic validation and documentation.
"""

from typing import List, Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field
from enum import Enum


class WorkflowStep(str, Enum):
    """Current step in the conversation workflow."""
    GREETING = "greeting"
    GATHERING_INFO = "gathering_info"
    SEARCHING = "searching"
    CONFIRMING = "confirming"
    EXECUTING = "executing"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    ERROR = "error"


# =============================================================================
# Request Models
# =============================================================================

class ChatRequest(BaseModel):
    """Request body for sending a chat message."""
    
    session_id: Optional[str] = Field(
        default=None,
        description="Session ID for continuing a conversation. If not provided, a new session is created."
    )
    message: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="The user's message"
    )
    
    class Config:
        json_schema_extra = {
            "example": {
                "session_id": "abc123",
                "message": "I need infrastructure for my ML project"
            }
        }


class StartSessionRequest(BaseModel):
    """Request body for starting a new session."""
    
    user_id: Optional[str] = Field(
        default=None,
        description="Optional user identifier"
    )


# =============================================================================
# Response Models
# =============================================================================

class MessageResponse(BaseModel):
    """A single message in the conversation."""
    
    role: str = Field(..., description="Message role: 'user' or 'assistant'")
    content: str = Field(..., description="Message content")
    timestamp: Optional[str] = Field(default=None, description="ISO timestamp")


class GatheredInfo(BaseModel):
    """Information gathered from the user."""
    
    project_name: Optional[str] = None
    environment: Optional[str] = None
    resource_types: Optional[List[str]] = None
    region: Optional[str] = None


class ExecutionResult(BaseModel):
    """Results from executing an infrastructure request."""
    
    branch_name: Optional[str] = None
    branch_url: Optional[str] = None
    pr_number: Optional[str] = None
    pr_url: Optional[str] = None
    files_created: Optional[List[str]] = None


class ChatResponse(BaseModel):
    """Response from a chat message."""
    
    session_id: str = Field(..., description="Session ID for continuing the conversation")
    message: str = Field(..., description="The assistant's response")
    current_step: WorkflowStep = Field(..., description="Current workflow step")
    gathered_info: GatheredInfo = Field(
        default_factory=GatheredInfo,
        description="Information gathered so far"
    )
    execution_result: Optional[ExecutionResult] = Field(
        default=None,
        description="Execution results (if completed)"
    )
    
    class Config:
        json_schema_extra = {
            "example": {
                "session_id": "abc123",
                "message": "What's your project name?",
                "current_step": "gathering_info",
                "gathered_info": {
                    "project_name": None,
                    "environment": "Dev",
                    "resource_types": ["kv", "openai-instance"],
                    "region": "northeurope"
                },
                "execution_result": None
            }
        }


class SessionHistoryResponse(BaseModel):
    """Response containing session history."""
    
    session_id: str
    messages: List[MessageResponse]
    current_step: WorkflowStep
    gathered_info: GatheredInfo
    created_at: Optional[str] = None


class HealthResponse(BaseModel):
    """Health check response."""
    
    status: str = Field(default="healthy")
    version: str = Field(default="0.1.0")
    timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    services: Dict[str, str] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    """Error response."""
    
    error: str = Field(..., description="Error message")
    detail: Optional[str] = Field(default=None, description="Detailed error information")
    session_id: Optional[str] = Field(default=None, description="Session ID if available")


# =============================================================================
# Template/Resource Models
# =============================================================================

class ResourceTypeInfo(BaseModel):
    """Information about a supported resource type."""
    
    name: str
    display_name: str
    dependencies: List[str] = []
    required: bool = False


class AvailableResourcesResponse(BaseModel):
    """Response listing available resource types."""
    
    resources: List[ResourceTypeInfo]


class TemplateInfo(BaseModel):
    """Information about an indexed template."""
    
    project_name: str
    resource_type: str
    environment: str
    file_path: str
    last_modified: str


class TemplateSearchResponse(BaseModel):
    """Response from template search."""
    
    projects: List[str]
    total_templates: int
    templates: List[TemplateInfo]