# src/api/main.py
"""
FastAPI application for Infra-Agent MVP.

This is the main entry point for the API server.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes import router
from src.utils.logging import get_logger

logger = get_logger(__name__)

# Create FastAPI app
app = FastAPI(
    title="Infra-Agent API",
    description="""
    ## Infrastructure Provisioning Agent API
    
    This API powers the Infra-Agent, an intelligent assistant that helps 
    business users request Azure cloud infrastructure through natural conversation.
    
    ### Features
    
    - **Chat Interface**: Multi-turn conversation to gather requirements
    - **Intelligent Suggestions**: Suggests appropriate resources based on use case
    - **Template-Based**: Uses existing infrastructure as templates
    - **Automated PR Creation**: Creates branches and pull requests automatically
    
    ### Workflow
    
    1. Start a chat session
    2. Describe what infrastructure you need
    3. Agent asks clarifying questions (project name, environment, resources)
    4. Agent finds matching templates
    5. Confirm the plan
    6. Agent creates branch, files, and PR
    7. DevOps engineer reviews and approves
    """,
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# Add CORS middleware (allows Streamlit to connect)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, restrict this
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routes
app.include_router(router, prefix="/api")


# Root endpoint
@app.get("/", tags=["Root"])
async def root():
    """Root endpoint with API information."""
    return {
        "name": "Infra-Agent API",
        "version": "0.1.0",
        "docs": "/docs",
        "health": "/api/health"
    }


# Startup event
@app.on_event("startup")
async def startup_event():
    """Initialize services on startup."""
    logger.info("Starting Infra-Agent API...")
    
    # Initialize services (lazy loading, but log readiness)
    try:
        from src.utils.config import get_settings
        settings = get_settings()
        errors = settings.validate()
        
        if errors:
            logger.warning(f"Configuration warnings: {errors}")
        else:
            logger.info("Configuration validated successfully")
        
        logger.info("Infra-Agent API started successfully")
        
    except Exception as e:
        logger.error(f"Error during startup: {e}")


# Shutdown event
@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    logger.info("Shutting down Infra-Agent API...")