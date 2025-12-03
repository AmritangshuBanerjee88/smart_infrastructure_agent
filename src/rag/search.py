# src/rag/search.py
"""
Search service for finding Terraform templates.

This module provides the main search interface used by the Template Agent
to find relevant templates based on user requirements.

Key Features:
- Filter by resource type and environment
- Sort by recency (last_modified) - most recent first
- Semantic search for similar projects
- Automatic dependency inclusion
"""

from typing import List, Optional, Dict, Any
from dataclasses import dataclass, field

from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.models import VectorizedQuery

from src.llm import get_llm
from src.utils.config import get_settings
from src.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class TemplateSearchResult:
    """
    A single template search result.
    
    Attributes:
        id: Document ID
        file_path: Path to the HCL file
        project_name: Source project name
        resource_type: Type of resource
        environment: Environment (Dev/QA/Prod)
        region: Azure region
        dependencies: List of dependencies
        content: Full HCL content
        last_modified: Last modification timestamp
        score: Search relevance score
    """
    id: str
    file_path: str
    project_name: str
    resource_type: str
    environment: str
    region: str
    dependencies: List[str]
    content: str
    last_modified: str
    score: float = 0.0
    
    def __repr__(self) -> str:
        return (
            f"TemplateSearchResult(project='{self.project_name}', "
            f"resource='{self.resource_type}', env='{self.environment}')"
        )


@dataclass 
class ProjectTemplates:
    """
    Collection of templates for a single project.
    
    Groups all the HCL files that belong to the same project,
    making it easy to copy an entire project structure.
    """
    project_name: str
    environment: str
    region: str
    last_modified: str
    templates: List[TemplateSearchResult] = field(default_factory=list)
    
    @property
    def resource_types(self) -> List[str]:
        """Get list of resource types in this project."""
        return [t.resource_type for t in self.templates]
    
    def get_template(self, resource_type: str) -> Optional[TemplateSearchResult]:
        """Get a specific template by resource type."""
        for t in self.templates:
            if t.resource_type == resource_type:
                return t
        return None
    
    def __repr__(self) -> str:
        return (
            f"ProjectTemplates(project='{self.project_name}', "
            f"env='{self.environment}', resources={self.resource_types})"
        )


class TemplateSearchService:
    """
    Search service for finding Terraform templates.
    
    This is the main interface used by the Template Agent to find
    relevant templates based on user requirements.
    
    Usage:
        search = TemplateSearchService()
        
        # Find templates for specific resources
        results = search.search_templates(
            resource_types=["openai-instance", "kv"],
            environment="Dev"
        )
        
        # Get the most recent project with these resources
        project = results[0]  # Already sorted by recency
        print(project.project_name)
        print(project.templates)
    """
    
    def __init__(self):
        """Initialize the search service."""
        settings = get_settings()
        
        self.endpoint = settings.azure_search.endpoint
        self.index_name = settings.azure_search.index_name
        self.credential = AzureKeyCredential(settings.azure_search.api_key)
        
        self.search_client = SearchClient(
            endpoint=self.endpoint,
            index_name=self.index_name,
            credential=self.credential
        )
        
        self.llm = get_llm()
        self.settings = settings
        
        logger.info("Template Search Service initialized")
    
    def search_templates(
        self,
        resource_types: List[str],
        environment: str,
        include_dependencies: bool = True,
        top_projects: int = 3
    ) -> List[ProjectTemplates]:
        """
        Search for templates matching the requested resources.
        
        This is the main search method. It:
        1. Expands resource types to include dependencies if requested
        2. Searches for all matching templates
        3. Groups results by project
        4. Returns projects sorted by recency (most recent first)
        
        Args:
            resource_types: List of resource types needed (e.g., ["openai-instance", "kv"])
            environment: Target environment (Dev, QA, Prod)
            include_dependencies: If True, automatically include required dependencies
            top_projects: Maximum number of projects to return
        
        Returns:
            List of ProjectTemplates, sorted by recency (most recent first)
        """
        logger.info(
            "Searching templates",
            resource_types=resource_types,
            environment=environment
        )
        
        # Expand to include dependencies
        if include_dependencies:
            resource_types = self._expand_with_dependencies(resource_types)
            logger.debug(f"Expanded resource types: {resource_types}")
        
        # Build the filter
        # We want: environment matches AND resource_type in our list
        resource_filter = " or ".join([
            f"resource_type eq '{rt}'" for rt in resource_types
        ])
        filter_expr = f"environment eq '{environment}' and ({resource_filter})"
        
        logger.debug(f"Search filter: {filter_expr}")
        
        try:
            # Execute search
            results = self.search_client.search(
                search_text="*",  # Match all (we're filtering)
                filter=filter_expr,
                order_by=["last_modified desc"],  # Most recent first!
                top=100,  # Get enough to group by project
                select=[
                    "id", "file_path", "project_name", "resource_type",
                    "environment", "region", "dependencies", "content",
                    "last_modified"
                ]
            )
            
            # Convert to TemplateSearchResult objects
            search_results = []
            for result in results:
                search_results.append(TemplateSearchResult(
                    id=result["id"],
                    file_path=result["file_path"],
                    project_name=result["project_name"],
                    resource_type=result["resource_type"],
                    environment=result["environment"],
                    region=result["region"],
                    dependencies=result.get("dependencies", []),
                    content=result["content"],
                    last_modified=result["last_modified"],
                    score=result.get("@search.score", 0.0)
                ))
            
            logger.info(f"Found {len(search_results)} matching templates")
            
            # Group by project
            projects = self._group_by_project(search_results, resource_types)
            
            # Sort by recency and limit
            projects.sort(key=lambda p: p.last_modified, reverse=True)
            projects = projects[:top_projects]
            
            logger.info(
                "Search complete",
                projects_found=len(projects),
                top_project=projects[0].project_name if projects else None
            )
            
            return projects
            
        except Exception as e:
            logger.error(f"Search error: {e}")
            return []
    
    def search_by_semantic(
        self,
        query: str,
        environment: str,
        top: int = 10
    ) -> List[TemplateSearchResult]:
        """
        Semantic search using natural language query.
        
        Use this for more flexible searches where the user describes
        what they need in natural language.
        
        Args:
            query: Natural language query (e.g., "machine learning infrastructure with databricks")
            environment: Target environment
            top: Maximum results to return
        
        Returns:
            List of matching templates
        """
        logger.info(f"Semantic search: '{query}' in {environment}")
        
        try:
            # Generate embedding for query
            query_embedding = self.llm.embed(query)
            
            # Create vector query
            vector_query = VectorizedQuery(
                vector=query_embedding,
                k_nearest_neighbors=top,
                fields="content_vector"
            )
            
            # Execute search
            results = self.search_client.search(
                search_text=None,
                vector_queries=[vector_query],
                filter=f"environment eq '{environment}'",
                top=top,
                select=[
                    "id", "file_path", "project_name", "resource_type",
                    "environment", "region", "dependencies", "content",
                    "last_modified"
                ]
            )
            
            search_results = []
            for result in results:
                search_results.append(TemplateSearchResult(
                    id=result["id"],
                    file_path=result["file_path"],
                    project_name=result["project_name"],
                    resource_type=result["resource_type"],
                    environment=result["environment"],
                    region=result["region"],
                    dependencies=result.get("dependencies", []),
                    content=result["content"],
                    last_modified=result["last_modified"],
                    score=result.get("@search.score", 0.0)
                ))
            
            logger.info(f"Semantic search found {len(search_results)} results")
            return search_results
            
        except Exception as e:
            logger.error(f"Semantic search error: {e}")
            return []
    
    def get_project_templates(
        self,
        project_name: str,
        environment: str
    ) -> Optional[ProjectTemplates]:
        """
        Get all templates for a specific project.
        
        Args:
            project_name: Name of the project
            environment: Environment (Dev/QA/Prod)
        
        Returns:
            ProjectTemplates with all files, or None if not found
        """
        logger.debug(f"Getting templates for project: {project_name} ({environment})")
        
        try:
            filter_expr = f"project_name eq '{project_name}' and environment eq '{environment}'"
            
            results = self.search_client.search(
                search_text="*",
                filter=filter_expr,
                order_by=["last_modified desc"],
                top=50,
                select=[
                    "id", "file_path", "project_name", "resource_type",
                    "environment", "region", "dependencies", "content",
                    "last_modified"
                ]
            )
            
            templates = []
            last_modified = ""
            region = "northeurope"
            
            for result in results:
                templates.append(TemplateSearchResult(
                    id=result["id"],
                    file_path=result["file_path"],
                    project_name=result["project_name"],
                    resource_type=result["resource_type"],
                    environment=result["environment"],
                    region=result["region"],
                    dependencies=result.get("dependencies", []),
                    content=result["content"],
                    last_modified=result["last_modified"],
                    score=0.0
                ))
                
                # Track most recent and region
                if not last_modified or result["last_modified"] > last_modified:
                    last_modified = result["last_modified"]
                    region = result["region"]
            
            if templates:
                return ProjectTemplates(
                    project_name=project_name,
                    environment=environment,
                    region=region,
                    last_modified=last_modified,
                    templates=templates
                )
            
            return None
            
        except Exception as e:
            logger.error(f"Error getting project templates: {e}")
            return None
    
    def _expand_with_dependencies(self, resource_types: List[str]) -> List[str]:
        """
        Expand resource types to include required dependencies.
        
        For example, if user requests "openai-instance", we automatically
        include "resourcegroup" and "kv" since they're required.
        """
        expanded = set(resource_types)
        
        # Always include resourcegroup if any resources are requested
        if resource_types:
            expanded.add("resourcegroup")
        
        # Get dependency info from settings
        for rt_name in resource_types:
            rt = self.settings.get_resource_type(rt_name)
            if rt and rt.dependencies:
                expanded.update(rt.dependencies)
        
        return list(expanded)
    
    def _group_by_project(
        self,
        results: List[TemplateSearchResult],
        requested_types: List[str]
    ) -> List[ProjectTemplates]:
        """
        Group search results by project.
        
        Returns projects that have the best coverage of requested resource types.
        """
        # Group templates by project
        project_map: Dict[str, List[TemplateSearchResult]] = {}
        
        for result in results:
            key = f"{result.project_name}|{result.environment}"
            if key not in project_map:
                project_map[key] = []
            project_map[key].append(result)
        
        # Create ProjectTemplates objects
        projects = []
        for key, templates in project_map.items():
            # Calculate coverage score
            available_types = set(t.resource_type for t in templates)
            requested_set = set(requested_types)
            coverage = len(available_types & requested_set) / len(requested_set) if requested_set else 0
            
            # Only include projects with at least 50% coverage
            if coverage >= 0.5:
                # Get metadata from first template
                first = templates[0]
                
                # Find most recent last_modified
                last_modified = max(t.last_modified for t in templates)
                
                projects.append(ProjectTemplates(
                    project_name=first.project_name,
                    environment=first.environment,
                    region=first.region,
                    last_modified=last_modified,
                    templates=templates
                ))
        
        return projects
    
    def get_available_resource_types(self, environment: str) -> List[str]:
        """
        Get list of available resource types in an environment.
        
        Useful for showing users what resources are available.
        """
        try:
            results = self.search_client.search(
                search_text="*",
                filter=f"environment eq '{environment}'",
                facets=["resource_type"],
                top=0
            )
            
            facets = results.get_facets()
            if facets and "resource_type" in facets:
                return [f["value"] for f in facets["resource_type"]]
            return []
            
        except Exception as e:
            logger.error(f"Error getting resource types: {e}")
            return []


# Singleton instance
_search_instance: Optional[TemplateSearchService] = None


def get_search_service() -> TemplateSearchService:
    """
    Get the Template Search Service instance (singleton).
    
    Usage:
        from src.rag.search import get_search_service
        
        search = get_search_service()
        results = search.search_templates(...)
    """
    global _search_instance
    if _search_instance is None:
        _search_instance = TemplateSearchService()
    return _search_instance