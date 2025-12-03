# src/tools/__init__.py
"""
Tools module for Infra-Agent MVP.

This module provides tools for:
- Azure DevOps operations (branches, PRs)
- HCL file generation

Usage:
    from src.tools import get_devops_client, generate_hcl_files
    
    # Azure DevOps operations
    client = get_devops_client()
    client.create_branch("feature/my-branch")
    
    # File generation
    files = generate_hcl_files(templates, "my-project", "Dev", "northeurope")
"""

from src.tools.azure_devops import AzureDevOpsClient, get_devops_client
from src.tools.file_generator import (
    generate_hcl_files,
    customize_hcl_content,
    generate_variables_yaml,
    order_resources_by_dependency
)

__all__ = [
    "AzureDevOpsClient",
    "get_devops_client",
    "generate_hcl_files",
    "customize_hcl_content",
    "generate_variables_yaml",
    "order_resources_by_dependency"
]