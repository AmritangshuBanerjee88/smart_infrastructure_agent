# src/api/routes.py
"""
FastAPI route definitions.

This module defines all the API endpoints for the Infra-Agent.
"""

from typing import Optional
from fastapi import APIRouter, HTTPException, Query

from src.api.models import (
    ChatRequest,
    ChatResponse,
    StartSessionRequest,
    SessionHistoryResponse,
    HealthResponse,
    ErrorResponse,
    GatheredInfo,
    ExecutionResult,
    MessageResponse,
    WorkflowStep,
    AvailableResourcesResponse,
    ResourceTypeInfo,
)
from src.api.session_manager import get_session_manager
from src.utils.config import get_settings
from src.utils.logging import get_logger

logger = get_logger(__name__)

# Create router
router = APIRouter()


# =============================================================================
# Health Check
# =============================================================================

@router.get(
    "/health",
    response_model=HealthResponse,
    tags=["Health"],
    summary="Health check endpoint"
)
async def health_check():
    """
    Check the health of the API and its dependencies.
    
    Returns service status for:
    - API
    - LLM (Azure OpenAI)
    - Search (Azure AI Search)
    - Database (SQLite)
    """
    from datetime import datetime
    
    services = {}
    
    # Check LLM
    try:
        from src.llm import get_llm
        llm = get_llm()
        services["llm"] = "healthy"
    except Exception as e:
        services["llm"] = f"unhealthy: {str(e)[:50]}"
    
    # Check Search
    try:
        from src.rag import get_search_service
        search = get_search_service()
        services["search"] = "healthy"
    except Exception as e:
        services["search"] = f"unhealthy: {str(e)[:50]}"
    
    # Check Database
    try:
        from src.utils.db import get_database
        db = get_database()
        services["database"] = "healthy"
    except Exception as e:
        services["database"] = f"unhealthy: {str(e)[:50]}"
    
    # Overall status
    all_healthy = all(v == "healthy" for v in services.values())
    
    return HealthResponse(
        status="healthy" if all_healthy else "degraded",
        version="0.1.0",
        timestamp=datetime.utcnow().isoformat(),
        services=services
    )


# =============================================================================
# Chat Endpoints
# =============================================================================

@router.post(
    "/chat",
    response_model=ChatResponse,
    responses={400: {"model": ErrorResponse}},
    tags=["Chat"],
    summary="Send a chat message"
)
async def chat(request: ChatRequest):
    """
    Send a message and get a response from the infrastructure agent.
    
    If no session_id is provided, a new session is created.
    The agent will guide you through requesting infrastructure.
    """
    logger.info(f"Chat request: session={request.session_id}, message={request.message[:50]}...")
    
    manager = get_session_manager()
    
    try:
        if request.session_id:
            # Continue existing session
            response = manager.chat(request.session_id, request.message)
            
            if response is None:
                # Session not found, create new one
                logger.warning(f"Session not found: {request.session_id}, creating new session")
                session_id, greeting = manager.create_session()
                # Send the message in the new session
                response = manager.chat(session_id, request.message)
            else:
                session_id = request.session_id
        else:
            # Create new session
            session_id, greeting = manager.create_session()
            # Send the message
            response = manager.chat(session_id, request.message)
        
        # Get current state
        state = manager.get_session_state(session_id)
        
        # Build response
        gathered_info = GatheredInfo(
            project_name=state.get("project_name"),
            environment=state.get("environment"),
            resource_types=state.get("resource_types"),
            region=state.get("region")
        )
        
        execution_result = None
        if state.get("current_step") == "completed":
            execution_result = ExecutionResult(
                branch_name=state.get("branch_name"),
                branch_url=state.get("branch_url"),
                pr_number=state.get("pr_number"),
                pr_url=state.get("pr_url"),
                files_created=state.get("files_to_create")
            )
        
        return ChatResponse(
            session_id=session_id,
            message=response,
            current_step=WorkflowStep(state.get("current_step", "gathering_info")),
            gathered_info=gathered_info,
            execution_result=execution_result
        )
        
    except Exception as e:
        logger.error(f"Error in chat: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post(
    "/chat/start",
    response_model=ChatResponse,
    tags=["Chat"],
    summary="Start a new chat session"
)
async def start_session(request: StartSessionRequest = None):
    """
    Start a new chat session.
    
    Returns the greeting message from the agent.
    """
    logger.info("Starting new chat session")
    
    manager = get_session_manager()
    
    try:
        session_id, greeting = manager.create_session(
            user_id=request.user_id if request else None
        )
        
        state = manager.get_session_state(session_id)
        
        return ChatResponse(
            session_id=session_id,
            message=greeting,
            current_step=WorkflowStep(state.get("current_step", "greeting")),
            gathered_info=GatheredInfo(region=state.get("region")),
            execution_result=None
        )
        
    except Exception as e:
        logger.error(f"Error starting session: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get(
    "/chat/{session_id}/history",
    response_model=SessionHistoryResponse,
    responses={404: {"model": ErrorResponse}},
    tags=["Chat"],
    summary="Get session history"
)
async def get_session_history(session_id: str):
    """
    Get the full conversation history for a session.
    """
    logger.info(f"Getting history for session: {session_id}")
    
    manager = get_session_manager()
    
    state = manager.get_session_state(session_id)
    
    if state is None:
        raise HTTPException(status_code=404, detail="Session not found")
    
    messages = [
        MessageResponse(
            role=msg.get("role", "unknown"),
            content=msg.get("content", ""),
            timestamp=msg.get("timestamp")
        )
        for msg in state.get("messages", [])
    ]
    
    return SessionHistoryResponse(
        session_id=session_id,
        messages=messages,
        current_step=WorkflowStep(state.get("current_step", "gathering_info")),
        gathered_info=GatheredInfo(
            project_name=state.get("project_name"),
            environment=state.get("environment"),
            resource_types=state.get("resource_types"),
            region=state.get("region")
        )
    )


@router.delete(
    "/chat/{session_id}",
    tags=["Chat"],
    summary="Delete a session"
)
async def delete_session(session_id: str):
    """
    Delete a chat session.
    """
    logger.info(f"Deleting session: {session_id}")
    
    manager = get_session_manager()
    
    if manager.delete_session(session_id):
        return {"message": "Session deleted", "session_id": session_id}
    else:
        raise HTTPException(status_code=404, detail="Session not found")


@router.post(
    "/chat/{session_id}/reset",
    response_model=ChatResponse,
    responses={404: {"model": ErrorResponse}},
    tags=["Chat"],
    summary="Reset a session"
)
async def reset_session(session_id: str):
    """
    Reset a session and start fresh.
    """
    logger.info(f"Resetting session: {session_id}")
    
    manager = get_session_manager()
    
    greeting = manager.reset_session(session_id)
    
    if greeting is None:
        raise HTTPException(status_code=404, detail="Session not found")
    
    state = manager.get_session_state(session_id)
    
    return ChatResponse(
        session_id=session_id,
        message=greeting,
        current_step=WorkflowStep(state.get("current_step", "greeting")),
        gathered_info=GatheredInfo(region=state.get("region")),
        execution_result=None
    )


# =============================================================================
# Resource Information
# =============================================================================

@router.get(
    "/resources",
    response_model=AvailableResourcesResponse,
    tags=["Resources"],
    summary="Get available resource types"
)
async def get_available_resources():
    """
    Get list of available Azure resource types that can be provisioned.
    """
    settings = get_settings()
    
    resources = [
        ResourceTypeInfo(
            name=rt.name,
            display_name=rt.display_name,
            dependencies=rt.dependencies,
            required=rt.required
        )
        for rt in settings.resource_types.values()
    ]
    
    return AvailableResourcesResponse(resources=resources)