# src/rag/hcl_parser.py
"""
HCL-Aware Parser for Terraform/Terragrunt files.

This module parses HCL files and extracts structured metadata for optimal
retrieval in the RAG system. It understands your repository's conventions.

Updated to handle various naming patterns found in real repositories.
"""

import re
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from pathlib import Path
from datetime import datetime

from src.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class HCLDocument:
    """
    Parsed HCL document with extracted metadata.
    """
    id: str
    file_path: str
    project_name: str
    resource_type: str
    environment: str
    region: str
    dependencies: List[str] = field(default_factory=list)
    variables_used: List[str] = field(default_factory=list)
    content: str = ""
    last_modified: str = ""
    commit_id: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for indexing."""
        return {
            "id": self.id,
            "file_path": self.file_path,
            "project_name": self.project_name,
            "resource_type": self.resource_type,
            "environment": self.environment,
            "region": self.region,
            "dependencies": self.dependencies,
            "variables_used": self.variables_used,
            "content": self.content,
            "last_modified": self.last_modified,
            "commit_id": self.commit_id
        }
    
    def __repr__(self) -> str:
        return (
            f"HCLDocument(project='{self.project_name}', "
            f"resource='{self.resource_type}', env='{self.environment}')"
        )


class HCLParser:
    """
    Parses HCL/Terragrunt files and extracts structured metadata.
    
    Updated to handle various naming patterns including:
    - resourcegroup/ or *-rg/ or *-resourcegroup/
    - adb-workspace/ or adbworkspace/ or *-adb/adbworkspace/
    - *-webapp-01/ or *-webapp/
    - Nested structures like genai-finance-adb/adbworkspace/
    """
    
    # Valid environments
    ENVIRONMENTS = ['Dev', 'QA', 'Prod']
    
    # Valid regions
    REGIONS = [
        'northeurope', 'westeurope', 'eastus', 'westus', 'eastus2',
        'centralus', 'southcentralus', 'northcentralus', 'westcentralus',
        'canadacentral', 'canadaeast', 'uksouth', 'ukwest',
        'australiaeast', 'australiasoutheast', 'southeastasia', 'eastasia',
        'swedencentral', 'switzerlandnorth', 'germanywestcentral'
    ]
    
    def __init__(self):
        """Initialize the parser."""
        logger.info("HCL Parser initialized")
    
    def parse_file(
        self,
        file_path: str,
        content: str,
        last_modified: Optional[str] = None,
        commit_id: Optional[str] = None
    ) -> Optional[HCLDocument]:
        """
        Parse an HCL file and extract all relevant metadata.
        """
        # Skip non-terragrunt files and config files
        if not self._should_parse_file(file_path):
            return None
        
        try:
            parts = Path(file_path).parts
            
            environment = self._extract_environment(parts)
            region = self._extract_region(parts)
            project_name = self._extract_project_name(parts, file_path)
            resource_type = self._extract_resource_type(file_path, parts)
            
            # Skip if we couldn't determine the resource type
            if resource_type == 'unknown' or resource_type is None:
                logger.debug(f"Skipping file with unknown resource type: {file_path}")
                return None
            
            # Parse content for dependencies and variables
            dependencies = self._parse_dependencies(content)
            variables_used = self._parse_variables(content)
            
            # Generate unique ID
            doc_id = self._generate_id(environment, region, project_name, resource_type)
            
            # Use current time if last_modified not provided
            if not last_modified:
                last_modified = datetime.utcnow().isoformat() + "Z"
            
            doc = HCLDocument(
                id=doc_id,
                file_path=file_path,
                project_name=project_name,
                resource_type=resource_type,
                environment=environment,
                region=region,
                dependencies=dependencies,
                variables_used=variables_used,
                content=content,
                last_modified=last_modified,
                commit_id=commit_id or ""
            )
            
            logger.debug(f"Parsed HCL file: {doc}")
            return doc
            
        except Exception as e:
            logger.error(f"Error parsing HCL file {file_path}: {e}")
            return None
    
    def _should_parse_file(self, file_path: str) -> bool:
        """Check if the file should be parsed."""
        # Must be .hcl file
        if not file_path.endswith('.hcl'):
            return False
        
        # Skip these files
        skip_patterns = [
            '/account.hcl',
            '/region.hcl',
            '/terragrunt.hcl',  # Root terragrunt files (not in resource folders)
            'variables.yaml',
            'variables.yml',
            '.terraform',
            '.git',
        ]
        
        file_path_lower = file_path.lower()
        
        # Must be a terragrunt.hcl inside a resource folder
        if not file_path.endswith('/terragrunt.hcl'):
            # Check if it's a named .hcl file that might be a resource
            if '/terragrunt.hcl' not in file_path:
                # It's a standalone .hcl file, check if it's a config file
                filename = Path(file_path).name.lower()
                if filename in ['account.hcl', 'region.hcl', 'terragrunt.hcl']:
                    return False
        
        for pattern in skip_patterns:
            # Check exact match for root config files
            if file_path.endswith(pattern):
                # But allow if it's inside a project folder structure
                # e.g., /project/resourcegroup/terragrunt.hcl is OK
                # but /Dev/terragrunt.hcl is not
                path_parts = Path(file_path).parts
                if pattern == '/terragrunt.hcl':
                    # Count how deep we are
                    # Good: .../project/resource-folder/terragrunt.hcl (deep)
                    # Bad: .../Dev/terragrunt.hcl (shallow)
                    try:
                        # Find environment position
                        env_idx = -1
                        for i, part in enumerate(path_parts):
                            if part in self.ENVIRONMENTS:
                                env_idx = i
                                break
                        
                        if env_idx >= 0:
                            # Should be at least 3 levels after env: env/region/project/resource/
                            depth_after_env = len(path_parts) - env_idx - 1
                            if depth_after_env < 3:
                                return False
                    except:
                        pass
                else:
                    return False
        
        return True
    
    def _extract_environment(self, parts: tuple) -> str:
        """Extract environment (Dev/QA/Prod) from path."""
        for part in parts:
            if part in self.ENVIRONMENTS:
                return part
        return 'Unknown'
    
    def _extract_region(self, parts: tuple) -> str:
        """Extract Azure region from path."""
        for part in parts:
            if part.lower() in [r.lower() for r in self.REGIONS]:
                return part
        return 'northeurope'
    
    def _extract_project_name(self, parts: tuple, file_path: str) -> str:
        """Extract project name from path."""
        try:
            # Find the environment index
            env_index = -1
            for i, part in enumerate(parts):
                if part in self.ENVIRONMENTS:
                    env_index = i
                    break
            
            if env_index == -1:
                return 'unknown-project'
            
            # Find region index (should be right after env)
            region_index = -1
            for i in range(env_index + 1, len(parts)):
                if parts[i].lower() in [r.lower() for r in self.REGIONS]:
                    region_index = i
                    break
            
            if region_index == -1:
                region_index = env_index  # Fallback
            
            # Project is the folder after region
            project_index = region_index + 1
            
            if project_index < len(parts):
                return parts[project_index]
            
        except Exception:
            pass
        
        return 'unknown-project'
    
    def _extract_resource_type(self, file_path: str, parts: tuple) -> Optional[str]:
        """
        Extract resource type from the file path.
        
        Handles various naming patterns:
        - /resourcegroup/terragrunt.hcl -> resourcegroup
        - /genai-harbor-rg/terragrunt.hcl -> resourcegroup
        - /genai-finance-adb/adbworkspace/terragrunt.hcl -> adbworkspace
        - /adb-workspace/terragrunt.hcl -> adbworkspace
        - /genai-kv/terragrunt.hcl -> kv
        - /genai-webapp-01/terragrunt.hcl -> webapp
        """
        # Get the parent folder of terragrunt.hcl
        path_obj = Path(file_path)
        
        if path_obj.name == 'terragrunt.hcl':
            # Get the immediate parent folder name
            parent_folder = path_obj.parent.name.lower()
            # Also get grandparent for nested structures
            grandparent_folder = path_obj.parent.parent.name.lower() if len(path_obj.parts) > 2 else ""
        else:
            # It's a named .hcl file
            parent_folder = path_obj.stem.lower()
            grandparent_folder = path_obj.parent.name.lower()
        
        # Resource type detection rules (order matters!)
        resource_patterns = [
            # Resource Group patterns
            (r'^resourcegroup$', 'resourcegroup'),
            (r'-rg$', 'resourcegroup'),
            (r'-resourcegroup$', 'resourcegroup'),
            (r'^rg$', 'resourcegroup'),
            
            # Databricks patterns - workspace
            (r'adbworkspace$', 'adbworkspace'),
            (r'adb-workspace$', 'adbworkspace'),
            (r'^adb-workspace$', 'adbworkspace'),
            (r'^adbworkspace$', 'adbworkspace'),
            
            # Databricks patterns - cluster
            (r'adb-cluster', 'adbcluster'),
            (r'adbcluster', 'adbcluster'),
            
            # Databricks patterns - SQL warehouse
            (r'adb-sqlwh', 'adbsqlwh'),
            (r'adbsqlwh', 'adbsqlwh'),
            
            # Key Vault patterns
            (r'-kv$', 'kv'),
            (r'^kv$', 'kv'),
            (r'keyvault$', 'kv'),
            (r'-keyvault$', 'kv'),
            
            # Storage patterns
            (r'-adlsgen2$', 'adlsgen2'),
            (r'-adlsgen2-', 'adlsgen2'),  # Handles -adlsgen2-Artworks
            (r'adlsgen2$', 'adlsgen2'),
            (r'^adlsgen2-', 'adlsgen2'),
            
            # Container Registry patterns
            (r'-acr$', 'acr'),
            (r'-acr-', 'acr'),  # Handles -acr-02
            (r'^acr$', 'acr'),
            (r'^genesis-acr', 'acr'),
            
            # Web App patterns
            (r'-webapp-\d+$', 'webapp'),
            (r'-webapp$', 'webapp'),
            (r'^webapp-\d+$', 'webapp'),
            (r'^webapp$', 'webapp'),
            
            # OpenAI patterns
            (r'openai-instance$', 'openai-instance'),
            (r'-openai-instance$', 'openai-instance'),
            (r'-openai$', 'openai-instance'),  # Simple openai folder
            
            # OpenAI model patterns
            (r'-gpt-.*-model$', 'openai-model'),
            (r'^gpt-.*-model$', 'openai-model'),
            (r'-model$', 'openai-model'),  # Generic model pattern
            (r'^genai-gpt-', 'openai-model'),
            (r'^genai-te-', 'openai-model'),  # text-embedding
            (r'^genai-o4-', 'openai-model'),  # o4-mini
            
            # Log Analytics Workspace patterns
            (r'-law$', 'law'),
            (r'^law$', 'law'),
            
            # Azure Data Factory
            (r'-adf$', 'adf'),
            (r'^adf$', 'adf'),
            
            # Redis Cache
            (r'-rediscache$', 'rediscache'),
            (r'rediscache$', 'rediscache'),
            
            # Language Service
            (r'languageservice$', 'languageservice'),
            (r'-ai-languageservice$', 'languageservice'),
        ]
        
        # First check parent folder
        for pattern, resource_type in resource_patterns:
            if re.search(pattern, parent_folder):
                return resource_type
        
        # Check grandparent for nested structures (e.g., genai-finance-adb/adbworkspace/)
        # In this case, parent is "adbworkspace", which we already checked
        # But for things like genai-finance-openai/genai-finance-openai-instance/
        # we need to check if parent indicates a sub-resource
        
        # For nested ADB structures, parent folder might be the resource type
        if grandparent_folder:
            # Check if this is a nested ADB structure
            if 'adb' in grandparent_folder:
                for pattern, resource_type in resource_patterns:
                    if re.search(pattern, parent_folder):
                        return resource_type
            
            # Check if grandparent is openai-related
            if 'openai' in grandparent_folder:
                for pattern, resource_type in resource_patterns:
                    if re.search(pattern, parent_folder):
                        return resource_type
        
        return 'unknown'
    
    def _parse_dependencies(self, content: str) -> List[str]:
        """Parse dependency blocks from HCL content."""
        dependencies = []
        
        dep_pattern = r'dependency\s+"([^"]+)"\s*\{[^}]*config_path\s*=\s*"([^"]+)"[^}]*\}'
        matches = re.findall(dep_pattern, content, re.DOTALL)
        
        for dep_name, config_path in matches:
            normalized = self._normalize_dependency(dep_name, config_path)
            if normalized and normalized not in dependencies:
                dependencies.append(normalized)
        
        simple_pattern = r'dependency\s+"([^"]+)"'
        simple_matches = re.findall(simple_pattern, content)
        
        for dep_name in simple_matches:
            normalized = self._normalize_dependency(dep_name, "")
            if normalized and normalized not in dependencies:
                dependencies.append(normalized)
        
        return dependencies
    
    def _normalize_dependency(self, dep_name: str, config_path: str) -> Optional[str]:
        """Normalize a dependency name to a standard resource type."""
        combined = f"{dep_name} {config_path}".lower()
        
        if 'resource_group' in combined or 'resourcegroup' in combined or '-rg' in combined:
            return 'resourcegroup'
        elif 'keyvault' in combined or 'key_vault' in combined or dep_name.lower() == 'kv' or '-kv' in combined:
            return 'kv'
        elif 'openai' in combined:
            return 'openai-instance'
        elif 'adbworkspace' in combined or 'adb-workspace' in combined or 'databricks_workspace' in combined:
            return 'adbworkspace'
        elif 'adbcluster' in combined or 'adb-cluster' in combined:
            return 'adbcluster'
        elif 'adlsgen2' in combined or 'storage' in combined:
            return 'adlsgen2'
        elif 'acr' in combined or 'container_registry' in combined:
            return 'acr'
        elif 'webapp' in combined or 'web_app' in combined:
            return 'webapp'
        
        return None
    
    def _parse_variables(self, content: str) -> List[str]:
        """Parse variables used from local.config.* references."""
        variables = []
        pattern = r'local\.config\.([a-zA-Z_][a-zA-Z0-9_]*)'
        matches = re.findall(pattern, content)
        seen = set()
        for var in matches:
            if var not in seen:
                variables.append(var)
                seen.add(var)
        return variables
    
    def _generate_id(
        self,
        environment: str,
        region: str,
        project_name: str,
        resource_type: str
    ) -> str:
        """Generate a unique document ID."""
        raw_id = f"{environment}-{region}-{project_name}-{resource_type}"
        normalized = raw_id.lower()
        normalized = re.sub(r'[^a-z0-9-]', '-', normalized)
        normalized = re.sub(r'-+', '-', normalized)
        normalized = normalized.strip('-')
        return normalized


# Singleton instance
_parser_instance: Optional[HCLParser] = None


def get_hcl_parser() -> HCLParser:
    """Get the HCL parser instance (singleton)."""
    global _parser_instance
    if _parser_instance is None:
        _parser_instance = HCLParser()
    return _parser_instance