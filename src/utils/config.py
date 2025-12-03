# src/utils/config.py
"""
Configuration loader for Infra-Agent MVP.

This module handles:
- Loading environment variables from .env file
- Loading application config from config.yaml
- Providing typed access to configuration values
"""

import os
from pathlib import Path
from typing import Optional, List, Dict, Any
from functools import lru_cache

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings
from dotenv import load_dotenv

# Load .env file from project root
# This makes environment variables available to the application
PROJECT_ROOT = Path(__file__).parent.parent.parent
load_dotenv(PROJECT_ROOT / ".env")


class AzureOpenAISettings(BaseSettings):
    """Azure OpenAI configuration."""
    
    endpoint: str = Field(
        default="",
        validation_alias="AZURE_OPENAI_ENDPOINT",
        description="Azure OpenAI endpoint URL"
    )
    api_key: str = Field(
        default="",
        validation_alias="AZURE_OPENAI_API_KEY",
        description="Azure OpenAI API key"
    )
    api_version: str = Field(
        default="2024-02-15-preview",
        validation_alias="AZURE_OPENAI_API_VERSION",
        description="Azure OpenAI API version"
    )
    chat_deployment: str = Field(
        default="gpt-4-1",
        validation_alias="AZURE_OPENAI_CHAT_DEPLOYMENT",
        description="Deployment name for chat model"
    )
    embedding_deployment: str = Field(
        default="text-embedding-3-large",
        validation_alias="AZURE_OPENAI_EMBEDDING_DEPLOYMENT",
        description="Deployment name for embedding model"
    )
    
    class Config:
        env_file = ".env"
        extra = "ignore"


class AzureSearchSettings(BaseSettings):
    """Azure AI Search configuration."""
    
    endpoint: str = Field(
        default="",
        validation_alias="AZURE_SEARCH_ENDPOINT",
        description="Azure AI Search endpoint URL"
    )
    api_key: str = Field(
        default="",
        validation_alias="AZURE_SEARCH_API_KEY",
        description="Azure AI Search API key"
    )
    index_name: str = Field(
        default="terraform-templates",
        validation_alias="AZURE_SEARCH_INDEX_NAME",
        description="Name of the search index"
    )
    
    class Config:
        env_file = ".env"
        extra = "ignore"


class AzureDevOpsSettings(BaseSettings):
    """Azure DevOps configuration."""
    
    org_url: str = Field(
        default="",
        validation_alias="AZURE_DEVOPS_ORG_URL",
        description="Azure DevOps organization URL"
    )
    project: str = Field(
        default="",
        validation_alias="AZURE_DEVOPS_PROJECT",
        description="Azure DevOps project name"
    )
    repo_name: str = Field(
        default="",
        validation_alias="AZURE_DEVOPS_REPO_NAME",
        description="Repository name"
    )
    pat: str = Field(
        default="",
        validation_alias="AZURE_DEVOPS_PAT",
        description="Personal Access Token"
    )
    base_branch: str = Field(
        default="develop",
        validation_alias="AZURE_DEVOPS_BASE_BRANCH",
        description="Base branch for creating feature branches"
    )
    
    class Config:
        env_file = ".env"
        extra = "ignore"


class AppSettings(BaseSettings):
    """General application settings."""
    
    log_level: str = Field(
        default="INFO",
        validation_alias="LOG_LEVEL"
    )
    database_url: str = Field(
        default="sqlite:///./data/infra_agent.db",
        validation_alias="DATABASE_URL"
    )
    
    class Config:
        env_file = ".env"
        extra = "ignore"


class ResourceType:
    """Represents a supported resource type."""
    
    def __init__(
        self,
        name: str,
        display_name: str,
        file_suffix: str,
        required: bool = False,
        dependencies: Optional[List[str]] = None
    ):
        self.name = name
        self.display_name = display_name
        self.file_suffix = file_suffix
        self.required = required
        self.dependencies = dependencies or []
    
    def __repr__(self):
        return f"ResourceType(name='{self.name}', display_name='{self.display_name}')"


class Settings:
    """
    Main settings class that aggregates all configuration.
    
    Usage:
        from src.utils.config import get_settings
        
        settings = get_settings()
        print(settings.azure_openai.endpoint)
        print(settings.azure_devops.org_url)
    """
    
    def __init__(self):
        # Load settings from environment variables
        self.azure_openai = AzureOpenAISettings()
        self.azure_search = AzureSearchSettings()
        self.azure_devops = AzureDevOpsSettings()
        self.app = AppSettings()
        
        # Load YAML config
        self._yaml_config = self._load_yaml_config()
        
        # Parse resource types from YAML
        self.resource_types = self._parse_resource_types()
        
        # Repository path configuration
        self.repo_base_path = self._yaml_config.get("repo", {}).get(
            "base_path", "terraform_modules_Azure"
        )
        self.environments = self._yaml_config.get("repo", {}).get(
            "environments", ["Dev", "QA", "Prod"]
        )
        self.default_region = self._yaml_config.get("repo", {}).get(
            "default_region", "northeurope"
        )
        
        # Branch configuration
        devops_config = self._yaml_config.get("azure_devops", {})
        self.branch_prefix = devops_config.get("branch_prefix", "feature/")
        self.branch_suffix = devops_config.get("branch_suffix", "-infra")
        self.pr_title_template = devops_config.get(
            "pr_title_template", 
            "Infrastructure Request: {project_name}"
        )
        self.pr_description_template = devops_config.get(
            "pr_description_template",
            "Automated infrastructure request for {project_name}"
        )
    
    def _load_yaml_config(self) -> Dict[str, Any]:
        """Load configuration from config.yaml."""
        config_path = PROJECT_ROOT / "config.yaml"
        
        if not config_path.exists():
            print(f"Warning: config.yaml not found at {config_path}")
            return {}
        
        with open(config_path, "r") as f:
            return yaml.safe_load(f) or {}
    
    def _parse_resource_types(self) -> Dict[str, ResourceType]:
        """Parse resource types from YAML config."""
        resource_types = {}
        
        resources_config = self._yaml_config.get("resources", {}).get("types", [])
        
        for resource in resources_config:
            rt = ResourceType(
                name=resource.get("name", ""),
                display_name=resource.get("display_name", ""),
                file_suffix=resource.get("file_suffix", ""),
                required=resource.get("required", False),
                dependencies=resource.get("dependencies", [])
            )
            resource_types[rt.name] = rt
        
        return resource_types
    
    def get_resource_type(self, name: str) -> Optional[ResourceType]:
        """Get a resource type by name."""
        return self.resource_types.get(name)
    
    def get_resource_display_options(self) -> List[str]:
        """Get list of resource display names for UI."""
        return [rt.display_name for rt in self.resource_types.values()]
    
    def get_resource_name_from_display(self, display_name: str) -> Optional[str]:
        """Convert display name back to resource type name."""
        for rt in self.resource_types.values():
            if rt.display_name == display_name:
                return rt.name
        return None
    
    def validate(self) -> List[str]:
        """
        Validate that all required settings are configured.
        Returns a list of error messages (empty if valid).
        """
        errors = []
        
        # Check Azure OpenAI
        if not self.azure_openai.endpoint:
            errors.append("AZURE_OPENAI_ENDPOINT is not set")
        if not self.azure_openai.api_key:
            errors.append("AZURE_OPENAI_API_KEY is not set")
        
        # Check Azure Search
        if not self.azure_search.endpoint:
            errors.append("AZURE_SEARCH_ENDPOINT is not set")
        if not self.azure_search.api_key:
            errors.append("AZURE_SEARCH_API_KEY is not set")
        
        # Check Azure DevOps
        if not self.azure_devops.org_url:
            errors.append("AZURE_DEVOPS_ORG_URL is not set")
        if not self.azure_devops.pat:
            errors.append("AZURE_DEVOPS_PAT is not set")
        
        return errors


# Cached settings instance (singleton pattern)
@lru_cache()
def get_settings() -> Settings:
    """
    Get the settings instance.
    
    This is cached, so calling it multiple times returns the same instance.
    
    Usage:
        from src.utils.config import get_settings
        
        settings = get_settings()
    """
    return Settings()


# For convenience, allow direct import of settings
settings = get_settings()