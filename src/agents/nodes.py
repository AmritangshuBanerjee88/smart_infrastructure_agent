# src/agents/nodes.py
"""
Node functions for the LangGraph agent system.

Each node represents a step in the workflow and contains the logic
for that step. Nodes receive the current state and return updates
to the state.

Node Types:
- greeting_node: Initial greeting
- gather_info_node: Collect project requirements
- search_templates_node: Find matching templates
- confirm_node: Get user confirmation
- execute_node: Create branch, files, PR
- complete_node: Final summary
- error_node: Handle errors
"""

import re
import json
from typing import Dict, Any, List, Optional

from src.agents.state import AgentState, Message, TemplateInfo
from src.agents.prompts import (
    ORCHESTRATOR_SYSTEM_PROMPT,
    REQUIREMENTS_AGENT_PROMPT,
    TEMPLATE_AGENT_PROMPT,
    CONFIRMATION_PROMPT,
    EXECUTION_SUMMARY_PROMPT,
    ERROR_PROMPT,
)
from src.llm import get_llm, Message as LLMMessage
from src.rag import get_search_service
from src.utils.config import get_settings
from src.utils.logging import get_logger

logger = get_logger(__name__)


def greeting_node(state: AgentState) -> Dict[str, Any]:
    """
    Initial greeting node.
    
    Welcomes the user and asks how they can help.
    """
    logger.info("Executing greeting_node")
    
    greeting_message = """Hello! 👋 I'm your Infrastructure Provisioning Assistant.

I can help you set up Azure cloud infrastructure by creating the necessary Terraform configurations and pull requests.

**I can provision:**
• Resource Groups
• Key Vaults
• Azure OpenAI instances
• Databricks Workspaces
• Storage Accounts (ADLS Gen2)
• Container Registries
• Web Apps

**What would you like to create today?**

Just describe your project or tell me what resources you need, and I'll guide you through the process."""

    return {
        "messages": [{"role": "assistant", "content": greeting_message}],
        "current_step": "gathering_info"
    }


def gather_info_node(state: AgentState) -> Dict[str, Any]:
    """
    Gather requirements from the user.
    
    This node:
    1. Analyzes the conversation to extract information
    2. Determines what's still missing
    3. Asks for missing information or moves to search
    """
    logger.info("Executing gather_info_node")
    
    llm = get_llm()
    settings = get_settings()
    
    # Get the last user message
    last_message = ""
    for msg in reversed(state.get("messages", [])):
        if msg["role"] == "user":
            last_message = msg["content"]
            break
    
    # Current gathered info
    project_name = state.get("project_name")
    environment = state.get("environment")
    resource_types = state.get("resource_types")
    
    # Try to extract information from the last message
    extracted = extract_requirements(last_message, state)
    
    # Update with extracted info
    if extracted.get("project_name"):
        project_name = extracted["project_name"]
    if extracted.get("environment"):
        environment = extracted["environment"]
    if extracted.get("resource_types"):
        resource_types = extracted["resource_types"]
    
    # Check what's missing
    missing = []
    if not project_name:
        missing.append("project_name")
    if not environment:
        missing.append("environment")
    if not resource_types:
        missing.append("resource_types")
    
    # If we have everything, move to search
    if not missing:
        logger.info("All requirements gathered, moving to search")
        return {
            "project_name": project_name,
            "environment": environment,
            "resource_types": resource_types,
            "current_step": "searching"
        }
    
    # Otherwise, ask for missing information
    gathered_summary = []
    if project_name:
        gathered_summary.append(f"✓ Project Name: {project_name}")
    if environment:
        gathered_summary.append(f"✓ Environment: {environment}")
    if resource_types:
        gathered_summary.append(f"✓ Resources: {', '.join(resource_types)}")
    
    gathered_info = "\n".join(gathered_summary) if gathered_summary else "Nothing gathered yet."
    
    # Build conversation history
    conversation_history = ""
    for msg in state.get("messages", [])[-6:]:  # Last 6 messages
        role = msg["role"].upper()
        conversation_history += f"{role}: {msg['content']}\n\n"
    
    # Ask LLM to generate next question
    prompt = REQUIREMENTS_AGENT_PROMPT.format(
        gathered_info=gathered_info,
        conversation_history=conversation_history
    )
    
    response = llm.chat([
        LLMMessage.system(ORCHESTRATOR_SYSTEM_PROMPT),
        LLMMessage.user(prompt + f"\n\nUser's last message: {last_message}")
    ])
    
    return {
        "messages": [{"role": "assistant", "content": response.text}],
        "project_name": project_name,
        "environment": environment,
        "resource_types": resource_types,
        "current_step": "gathering_info"
    }


def extract_requirements(message: str, state: AgentState) -> Dict[str, Any]:
    """
    Extract requirements from a user message using LLM.
    
    Args:
        message: User's message
        state: Current state
    
    Returns:
        Dictionary with extracted values
    """
    llm = get_llm()
    settings = get_settings()
    
    # Get available resource types
    available_resources = list(settings.resource_types.keys())
    resource_display_map = {
        rt.display_name.lower(): rt.name 
        for rt in settings.resource_types.values()
    }
    
    extraction_prompt = f"""Extract infrastructure requirements from this message.

Message: "{message}"

Current state:
- Project Name: {state.get('project_name', 'Not set')}
- Environment: {state.get('environment', 'Not set')}  
- Resources: {state.get('resource_types', 'Not set')}

Available resource types: {', '.join(available_resources)}

Respond in JSON format:
{{
    "project_name": "extracted name or null",
    "environment": "Dev or QA or Prod or null",
    "resource_types": ["list", "of", "resources"] or null
}}

RULES:
- project_name must be lowercase with hyphens only (convert if needed)
- environment must be exactly: Dev, QA, or Prod
- resource_types must be from the available list
- Use null if not mentioned in the message
- Common mappings: "key vault"/"keyvault" -> "kv", "storage"/"blob" -> "adlsgen2", "openai"/"gpt" -> "openai-instance", "databricks" -> "adbworkspace"

JSON only, no explanation:"""

    response = llm.chat([LLMMessage.user(extraction_prompt)])
    
    try:
        # Extract JSON from response
        text = response.text.strip()
        # Handle markdown code blocks
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0]
        elif "```" in text:
            text = text.split("```")[1].split("```")[0]
        
        extracted = json.loads(text)
        
        # Validate and clean project name
        if extracted.get("project_name"):
            name = extracted["project_name"].lower()
            name = re.sub(r'[^a-z0-9-]', '-', name)
            name = re.sub(r'-+', '-', name).strip('-')
            extracted["project_name"] = name if name else None
        
        # Validate environment
        if extracted.get("environment"):
            env = extracted["environment"]
            if env not in ["Dev", "QA", "Prod"]:
                # Try to match
                env_lower = env.lower()
                if "dev" in env_lower:
                    extracted["environment"] = "Dev"
                elif "qa" in env_lower or "test" in env_lower:
                    extracted["environment"] = "QA"
                elif "prod" in env_lower:
                    extracted["environment"] = "Prod"
                else:
                    extracted["environment"] = None
        
        # Validate resource types
        if extracted.get("resource_types"):
            valid_resources = []
            for rt in extracted["resource_types"]:
                rt_lower = rt.lower().replace(" ", "").replace("_", "")
                
                # Direct match
                if rt in available_resources:
                    valid_resources.append(rt)
                # Common aliases
                elif "keyvault" in rt_lower or rt_lower == "kv":
                    valid_resources.append("kv")
                elif "openai" in rt_lower or "gpt" in rt_lower:
                    valid_resources.append("openai-instance")
                elif "databricks" in rt_lower and "cluster" not in rt_lower:
                    valid_resources.append("adbworkspace")
                elif "storage" in rt_lower or "adls" in rt_lower or "blob" in rt_lower:
                    valid_resources.append("adlsgen2")
                elif "container" in rt_lower or "acr" in rt_lower:
                    valid_resources.append("acr")
                elif "webapp" in rt_lower or "web" in rt_lower:
                    valid_resources.append("webapp")
                elif "resourcegroup" in rt_lower or rt_lower == "rg":
                    valid_resources.append("resourcegroup")
            
            extracted["resource_types"] = list(set(valid_resources)) if valid_resources else None
        
        logger.debug(f"Extracted requirements: {extracted}")
        return extracted
        
    except (json.JSONDecodeError, KeyError) as e:
        logger.warning(f"Failed to parse extraction response: {e}")
        return {}


def search_templates_node(state: AgentState) -> Dict[str, Any]:
    """
    Search for matching templates.
    
    Uses the RAG system to find the most recent matching templates.
    """
    logger.info("Executing search_templates_node")
    
    search = get_search_service()
    settings = get_settings()
    
    project_name = state.get("project_name", "")
    environment = state.get("environment", "Dev")
    resource_types = state.get("resource_types", [])
    
    # Always include resourcegroup
    if "resourcegroup" not in resource_types:
        resource_types = ["resourcegroup"] + resource_types
    
    # Search for templates
    results = search.search_templates(
        resource_types=resource_types,
        environment=environment,
        include_dependencies=True,
        top_projects=3
    )
    
    if not results:
        # No templates found
        error_msg = f"I couldn't find any existing templates for {', '.join(resource_types)} in {environment} environment."
        return {
            "messages": [{"role": "assistant", "content": error_msg}],
            "error_message": "No templates found",
            "current_step": "error"
        }
    
    # Use the most recent project
    source_project = results[0]
    
    # Build template info
    templates = []
    files_to_create = []
    
    for template in source_project.templates:
        if template.resource_type in resource_types:
            templates.append({
                "project_name": template.project_name,
                "resource_type": template.resource_type,
                "file_path": template.file_path,
                "content": template.content
            })
            
            # Generate new file path
            new_file = f"{settings.repo_base_path}/{environment}/{settings.default_region}/{project_name}/{project_name}-{template.resource_type}.hcl"
            files_to_create.append(new_file)
    
    # Add variables.yaml
    files_to_create.append(f"{settings.repo_base_path}/{environment}/{settings.default_region}/{project_name}/variables.yaml")
    
    # Generate confirmation message
    resource_list = "\n".join([f"  • {rt}" for rt in resource_types])
    file_list = "\n".join([f"  • `{f.split('/')[-1]}`" for f in files_to_create])
    
    confirmation_message = f"""I found a matching template from project **{source_project.project_name}** (last updated: {source_project.last_modified[:10]}).

Here's what I'll create for your project **{project_name}**:

**Environment:** {environment}
**Region:** {settings.default_region}

**Resources:**
{resource_list}

**Files to be created:**
{file_list}

**Branch:** `feature/{project_name}-infra`

The configurations will be customized with your project name and settings.

**Would you like me to proceed?** (yes/no/modify)"""

    return {
        "messages": [{"role": "assistant", "content": confirmation_message}],
        "source_project": source_project.project_name,
        "templates": templates,
        "files_to_create": files_to_create,
        "resource_types": resource_types,
        "current_step": "confirming"
    }


def confirm_node(state: AgentState) -> Dict[str, Any]:
    """
    Process user's confirmation response.
    
    Determines if the user confirmed, cancelled, or wants to modify.
    """
    logger.info("Executing confirm_node")
    
    # Get the last user message
    last_message = ""
    for msg in reversed(state.get("messages", [])):
        if msg["role"] == "user":
            last_message = msg["content"].lower()
            break
    
    # Simple keyword matching for confirmation
    confirm_words = ["yes", "yeah", "yep", "sure", "proceed", "go ahead", "confirm", "ok", "okay", "do it", "create"]
    cancel_words = ["no", "nope", "cancel", "stop", "nevermind", "never mind", "don't", "abort"]
    modify_words = ["change", "modify", "update", "different", "instead", "actually", "wait"]
    
    if any(word in last_message for word in confirm_words):
        return {"current_step": "executing"}
    elif any(word in last_message for word in cancel_words):
        cancel_message = "No problem! I've cancelled the request. Let me know if you'd like to start over or need help with anything else."
        return {
            "messages": [{"role": "assistant", "content": cancel_message}],
            "current_step": "cancelled"
        }
    elif any(word in last_message for word in modify_words):
        modify_message = "Sure, what would you like to change? You can update the:\n• Project name\n• Environment (Dev/QA/Prod)\n• Resources to include"
        return {
            "messages": [{"role": "assistant", "content": modify_message}],
            "current_step": "gathering_info"
        }
    else:
        # Unclear response, ask again
        clarify_message = "I didn't quite understand. Would you like me to proceed with creating the infrastructure? Please reply with **yes** to continue or **no** to cancel."
        return {
            "messages": [{"role": "assistant", "content": clarify_message}],
            "current_step": "confirming"
        }


def execute_node(state: AgentState) -> Dict[str, Any]:
    """
    Execute the infrastructure request.
    
    Creates branch, generates files, and creates PR.
    """
    logger.info("Executing execute_node")
    
    # Import here to avoid circular imports
    from src.tools.azure_devops import get_devops_client
    from src.tools.file_generator import generate_hcl_files
    
    project_name = state.get("project_name", "")
    environment = state.get("environment", "Dev")
    templates = state.get("templates", [])
    settings = get_settings()
    
    try:
        # Get DevOps client
        devops = get_devops_client()
        
        # Create branch name
        branch_name = f"feature/{project_name}-infra"
        
        # Generate files from templates
        files = generate_hcl_files(
            templates=templates,
            project_name=project_name,
            environment=environment,
            region=settings.default_region
        )
        
        # Create branch
        progress_msg = f"⏳ Creating branch `{branch_name}`..."
        logger.info(progress_msg)
        
        branch_result = devops.create_branch(branch_name)
        if not branch_result["success"]:
            raise Exception(f"Failed to create branch: {branch_result.get('error')}")
        
        # Push files
        progress_msg = f"⏳ Creating {len(files)} configuration files..."
        logger.info(progress_msg)
        
        push_result = devops.push_files(
            branch_name=branch_name,
            files=files,
            commit_message=f"Add infrastructure configuration for {project_name}"
        )
        if not push_result["success"]:
            raise Exception(f"Failed to push files: {push_result.get('error')}")
        
        # Create PR
        progress_msg = "⏳ Creating pull request..."
        logger.info(progress_msg)
        
        pr_title = f"Infrastructure Request: {project_name}"
        pr_description = f"""## Automated Infrastructure Request

**Project:** {project_name}
**Environment:** {environment}
**Resources:** {', '.join(state.get('resource_types', []))}

This PR was automatically generated by the Infra-Agent system.

### Files Created
{chr(10).join(['- ' + f['path'] for f in files])}

### Review Checklist
- [ ] Resource naming follows conventions
- [ ] Variables are correctly set
- [ ] Dependencies are properly defined
- [ ] No sensitive data exposed
"""
        
        pr_result = devops.create_pull_request(
            source_branch=branch_name,
            title=pr_title,
            description=pr_description
        )
        if not pr_result["success"]:
            raise Exception(f"Failed to create PR: {pr_result.get('error')}")
        
        # Success!
        branch_url = branch_result.get("url", "")
        pr_number = pr_result.get("pr_number", "")
        pr_url = pr_result.get("url", "")
        
        files_created = [f["path"] for f in files]
        
        success_message = f"""✅ **Success!** Your infrastructure request has been created.

**Branch:** [`{branch_name}`]({branch_url})

**Pull Request:** [#{pr_number}]({pr_url})

**Files Created:**
{chr(10).join(['• `' + f.split('/')[-1] + '`' for f in files_created])}

### What's Next?
1. A DevOps engineer will review your pull request
2. Once approved, the CI/CD pipeline will validate the configuration
3. After validation, the infrastructure will be deployed

Is there anything else you'd like me to help you with?"""

        return {
            "messages": [{"role": "assistant", "content": success_message}],
            "branch_name": branch_name,
            "branch_url": branch_url,
            "pr_number": str(pr_number),
            "pr_url": pr_url,
            "current_step": "completed"
        }
        
    except Exception as e:
        logger.error(f"Error in execute_node: {e}")
        error_message = f"I encountered an error while creating your infrastructure: {str(e)}\n\nPlease try again or contact the DevOps team for assistance."
        return {
            "messages": [{"role": "assistant", "content": error_message}],
            "error_message": str(e),
            "current_step": "error"
        }


def error_node(state: AgentState) -> Dict[str, Any]:
    """
    Handle errors gracefully.
    """
    logger.info("Executing error_node")
    
    error_msg = state.get("error_message", "An unknown error occurred")
    
    response = f"""I apologize, but I encountered an issue:

**Error:** {error_msg}

**What you can do:**
1. Try starting over with a new request
2. Contact the DevOps team for assistance
3. Check if there are any ongoing system issues

Would you like to try again?"""

    return {
        "messages": [{"role": "assistant", "content": response}],
        "current_step": "error"
    }


def route_by_step(state: AgentState) -> str:
    """
    Router function that determines the next node based on current step.
    
    This is used by the LangGraph conditional edges.
    """
    current_step = state.get("current_step", "greeting")
    
    logger.debug(f"Routing from step: {current_step}")
    
    if current_step == "greeting":
        return "greeting"
    elif current_step == "gathering_info":
        return "gather_info"
    elif current_step == "searching":
        return "search_templates"
    elif current_step == "confirming":
        return "confirm"
    elif current_step == "executing":
        return "execute"
    elif current_step in ["completed", "cancelled"]:
        return "end"
    elif current_step == "error":
        return "error"
    else:
        return "gather_info"