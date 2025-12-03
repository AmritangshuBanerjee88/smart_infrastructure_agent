#!/usr/bin/env python3
# scripts/index_templates.py
"""
Index Terraform templates from Azure DevOps repository.

This script:
1. Connects to your Azure DevOps repository
2. Scans for HCL files in the terraform_modules_Azure folder
3. Parses each file to extract metadata
4. Indexes all documents to Azure AI Search

Usage:
    # Index all templates
    python scripts/index_templates.py
    
    # Index with recreating the index first
    python scripts/index_templates.py --recreate-index
    
    # Index only Dev environment
    python scripts/index_templates.py --environment Dev
    
    # Dry run (don't actually index)
    python scripts/index_templates.py --dry-run
    
    # Use specific branch
    python scripts/index_templates.py --branch develop
    
    # Use specific base path
    python scripts/index_templates.py --base-path "/Infra-Bot/terraform_modules_Azure"
    
    # List all branches
    python scripts/index_templates.py --list-branches
"""

import sys
import argparse
import base64
from pathlib import Path
from typing import List, Optional
from datetime import datetime
from urllib.parse import quote

import httpx

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.rag import get_indexer, get_hcl_parser, HCLDocument
from src.utils.config import get_settings
from src.utils.logging import get_logger

logger = get_logger(__name__)


class AzureDevOpsClient:
    """
    Client for Azure DevOps REST API.
    
    This client handles authentication and provides methods to interact
    with repositories, including listing files and getting content.
    """
    
    def __init__(
        self, 
        org_url: str, 
        project: str, 
        repo_name: str, 
        pat: str,
        branch: Optional[str] = None
    ):
        """
        Initialize the client.
        
        Args:
            org_url: Organization URL (e.g., https://dev.azure.com/RB-Group)
            project: Project name
            repo_name: Repository name
            pat: Personal Access Token
            branch: Branch name (optional, uses default branch if not specified)
        """
        self.org_url = org_url.rstrip('/')
        self.project = project
        self.repo_name = repo_name
        self.branch = branch
        
        # Create Basic auth header from PAT
        auth_string = base64.b64encode(f":{pat}".encode()).decode()
        self.headers = {
            "Authorization": f"Basic {auth_string}",
            "Content-Type": "application/json"
        }
        
        self.client = httpx.Client(timeout=60.0)
        
        # Get the repository ID (more reliable than using name)
        self.repo_id = self._get_repository_id()
        
        # Get default branch if not specified
        if not self.branch:
            self.branch = self._get_default_branch()
        
        print(f"Connected to repository: {self.repo_name} (ID: {self.repo_id[:8]}...)")
        print(f"Using branch: {self.branch}")
    
    def _get_repository_id(self) -> str:
        """Get the repository ID from the name."""
        url = f"{self.org_url}/{self.project}/_apis/git/repositories/{self.repo_name}?api-version=7.0"
        
        response = self.client.get(url, headers=self.headers)
        
        if response.status_code == 404:
            # Try listing all repos to find it
            list_url = f"{self.org_url}/{self.project}/_apis/git/repositories?api-version=7.0"
            list_response = self.client.get(list_url, headers=self.headers)
            
            if list_response.status_code == 200:
                repos = list_response.json().get("value", [])
                print(f"\nAvailable repositories in {self.project}:")
                for repo in repos:
                    print(f"  - {repo['name']}")
                
                # Try to find a match
                for repo in repos:
                    if repo["name"].lower() == self.repo_name.lower():
                        return repo["id"]
                    if self.repo_name.lower() in repo["name"].lower():
                        print(f"\nDid you mean '{repo['name']}'?")
                        return repo["id"]
            
            raise ValueError(
                f"Repository '{self.repo_name}' not found in project '{self.project}'. "
                f"Please check the repository name."
            )
        
        response.raise_for_status()
        return response.json()["id"]
    
    def _get_default_branch(self) -> str:
        """Get the default branch of the repository."""
        url = f"{self.org_url}/{self.project}/_apis/git/repositories/{self.repo_id}?api-version=7.0"
        
        response = self.client.get(url, headers=self.headers)
        response.raise_for_status()
        
        default_branch = response.json().get("defaultBranch", "refs/heads/main")
        # Remove refs/heads/ prefix
        if default_branch.startswith("refs/heads/"):
            default_branch = default_branch[len("refs/heads/"):]
        
        return default_branch
    
    def list_branches(self) -> List[dict]:
        """List all branches in the repository."""
        url = (
            f"{self.org_url}/{self.project}/_apis/git/repositories/"
            f"{self.repo_id}/refs?filter=heads&api-version=7.0"
        )
        
        response = self.client.get(url, headers=self.headers)
        response.raise_for_status()
        
        return response.json().get("value", [])
    
    def get_items(
        self, 
        path: str = "/", 
        recursion_level: str = "Full"
    ) -> List[dict]:
        """
        Get items (files/folders) from the repository.
        
        Args:
            path: Path in the repository
            recursion_level: None, OneLevel, or Full
        
        Returns:
            List of items
        """
        url = (
            f"{self.org_url}/{self.project}/_apis/git/repositories/"
            f"{self.repo_id}/items"
        )
        
        params = {
            "scopePath": path,
            "recursionLevel": recursion_level,
            "versionDescriptor.version": self.branch,
            "versionDescriptor.versionType": "branch",
            "api-version": "7.0"
        }
        
        response = self.client.get(url, headers=self.headers, params=params)
        
        if response.status_code == 404:
            # Path might not exist, try to list root to help diagnose
            print(f"\n⚠️  Path '{path}' not found in repository.")
            print(f"Branch: {self.branch}")
            print("Let me check what's at the root of the repository...")
            
            root_response = self.client.get(
                url, 
                headers=self.headers, 
                params={
                    "recursionLevel": "OneLevel",
                    "versionDescriptor.version": self.branch,
                    "versionDescriptor.versionType": "branch",
                    "api-version": "7.0"
                }
            )
            
            if root_response.status_code == 200:
                items = root_response.json().get("value", [])
                print(f"\nRoot contents of repository (branch: {self.branch}):")
                for item in items:
                    item_type = "📁" if item.get("isFolder") else "📄"
                    print(f"  {item_type} {item.get('path', '')}")
                print()
                print("Please use --base-path with one of the folders above.")
            
            raise ValueError(f"Path '{path}' not found in repository on branch '{self.branch}'")
        
        response.raise_for_status()
        
        data = response.json()
        return data.get("value", [])
    
    def get_file_content(self, path: str) -> str:
        """
        Get the content of a file.
        
        Args:
            path: Path to the file
        
        Returns:
            File content as string
        """
        url = (
            f"{self.org_url}/{self.project}/_apis/git/repositories/"
            f"{self.repo_id}/items"
        )
        
        params = {
            "path": path,
            "versionDescriptor.version": self.branch,
            "versionDescriptor.versionType": "branch",
            "api-version": "7.0"
        }
        
        response = self.client.get(url, headers=self.headers, params=params)
        response.raise_for_status()
        
        return response.text
    
    def get_commits(self, path: str, top: int = 1) -> List[dict]:
        """
        Get commits for a path.
        
        Args:
            path: Path in the repository
            top: Number of commits to retrieve
        
        Returns:
            List of commits
        """
        url = (
            f"{self.org_url}/{self.project}/_apis/git/repositories/"
            f"{self.repo_id}/commits"
        )
        
        params = {
            "searchCriteria.itemPath": path,
            "searchCriteria.itemVersion.version": self.branch,
            "searchCriteria.itemVersion.versionType": "branch",
            "searchCriteria.$top": top,
            "api-version": "7.0"
        }
        
        try:
            response = self.client.get(url, headers=self.headers, params=params)
            response.raise_for_status()
            data = response.json()
            return data.get("value", [])
        except Exception:
            # If we can't get commit info, return empty list
            return []
    
    def close(self):
        """Close the client."""
        self.client.close()


def scan_repository(
    client: AzureDevOpsClient,
    parser,
    base_path: str = "/terraform_modules_Azure",
    environment_filter: Optional[str] = None
) -> List[HCLDocument]:
    """
    Scan the repository for HCL files and parse them.
    
    Args:
        client: Azure DevOps client
        parser: HCL parser
        base_path: Base path to scan
        environment_filter: If set, only scan this environment (Dev/QA/Prod)
    
    Returns:
        List of parsed HCL documents
    """
    documents = []
    
    print(f"\nScanning repository path: {base_path}")
    print(f"Branch: {client.branch}")
    print()
    
    try:
        # Get all items in the terraform modules folder
        items = client.get_items(path=base_path, recursion_level="Full")
        
        # Filter to only HCL files
        hcl_files = [
            item for item in items
            if item.get("gitObjectType") == "blob" 
            and item.get("path", "").endswith(".hcl")
        ]
        
        print(f"Found {len(hcl_files)} HCL files")
        print()
        
        for i, item in enumerate(hcl_files):
            file_path = item["path"]
            
            # Apply environment filter if specified
            if environment_filter:
                if f"/{environment_filter}/" not in file_path:
                    continue
            
            print(f"  [{i+1}/{len(hcl_files)}] Processing: {file_path}")
            
            try:
                # Get file content
                content = client.get_file_content(file_path)
                
                # Get last commit info
                commits = client.get_commits(file_path, top=1)
                
                last_modified = datetime.utcnow().isoformat() + "Z"
                commit_id = ""
                
                if commits:
                    commit = commits[0]
                    commit_date = commit.get("committer", {}).get("date", "")
                    if commit_date:
                        last_modified = commit_date
                    commit_id = commit.get("commitId", "")[:8]
                
                # Parse the file
                doc = parser.parse_file(
                    file_path=file_path.lstrip('/'),
                    content=content,
                    last_modified=last_modified,
                    commit_id=commit_id
                )
                
                if doc:
                    documents.append(doc)
                    print(f"    ✓ Parsed: {doc.resource_type} ({doc.project_name})")
                else:
                    print(f"    ⊘ Skipped (not a resource file)")
                    
            except Exception as e:
                print(f"    ✗ Error: {e}")
        
    except Exception as e:
        print(f"Error scanning repository: {e}")
        raise
    
    return documents


def main():
    """Main entry point."""
    # Set up argument parser
    arg_parser = argparse.ArgumentParser(
        description="Index Terraform templates from Azure DevOps",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # List all branches in the repository
  python scripts/index_templates.py --list-branches
  
  # Dry run to see what would be indexed
  python scripts/index_templates.py --branch "Infra-Bot" --dry-run
  
  # Index all templates from a specific branch
  python scripts/index_templates.py --branch "feature/infra-bot" --recreate-index
  
  # Index only Dev environment
  python scripts/index_templates.py --branch "Infra-Bot" --environment Dev
        """
    )
    
    arg_parser.add_argument(
        "--recreate-index",
        action="store_true",
        help="Recreate the search index before indexing"
    )
    arg_parser.add_argument(
        "--environment",
        type=str,
        choices=["Dev", "QA", "Prod"],
        help="Only index templates from this environment"
    )
    arg_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scan and parse files but don't index them"
    )
    arg_parser.add_argument(
        "--base-path",
        type=str,
        default="/terraform_modules_Azure",
        help="Base path to scan in the repository (default: /terraform_modules_Azure)"
    )
    arg_parser.add_argument(
        "--branch",
        type=str,
        default=None,
        help="Branch to scan (defaults to repository's default branch)"
    )
    arg_parser.add_argument(
        "--list-branches",
        action="store_true",
        help="List all branches and exit"
    )
    
    args = arg_parser.parse_args()
    
    # Validate settings
    settings = get_settings()
    errors = settings.validate()
    
    if errors:
        print("Configuration errors:")
        for error in errors:
            print(f"  - {error}")
        print("\nPlease fix your .env file and try again.")
        sys.exit(1)
    
    print("=" * 60)
    print("Terraform Template Indexer")
    print("=" * 60)
    print(f"Azure DevOps: {settings.azure_devops.org_url}")
    print(f"Project: {settings.azure_devops.project}")
    print(f"Repository: {settings.azure_devops.repo_name}")
    print(f"Search Index: {settings.azure_search.index_name}")
    if args.environment:
        print(f"Environment Filter: {args.environment}")
    if args.branch:
        print(f"Branch (specified): {args.branch}")
    if args.dry_run:
        print("Mode: DRY RUN (no indexing)")
    print()
    
    try:
        # Initialize Azure DevOps client
        print("Connecting to Azure DevOps...")
        ado_client = AzureDevOpsClient(
            org_url=settings.azure_devops.org_url,
            project=settings.azure_devops.project,
            repo_name=settings.azure_devops.repo_name,
            pat=settings.azure_devops.pat,
            branch=args.branch
        )
        print()
        
        # List branches if requested
        if args.list_branches:
            print("Available branches:")
            print("-" * 40)
            branches = ado_client.list_branches()
            for b in branches:
                name = b.get("name", "").replace("refs/heads/", "")
                print(f"  - {name}")
            print()
            print("Use --branch <branch-name> to specify which branch to index")
            ado_client.close()
            return
        
        hcl_parser = get_hcl_parser()
        
        # Recreate index if requested
        if args.recreate_index and not args.dry_run:
            print("Recreating search index...")
            indexer = get_indexer()
            indexer.create_index(recreate=True)
            print("✅ Index recreated")
            print()
        
        # Scan repository
        print("Scanning repository for HCL files...")
        documents = scan_repository(
            client=ado_client,
            parser=hcl_parser,
            base_path=args.base_path,
            environment_filter=args.environment
        )
        
        print()
        print(f"Found {len(documents)} parseable HCL documents")
        
        if not documents:
            print("No documents to index.")
            ado_client.close()
            return
        
        # Show summary by environment and resource type
        env_counts = {}
        resource_counts = {}
        project_counts = {}
        
        for doc in documents:
            env_counts[doc.environment] = env_counts.get(doc.environment, 0) + 1
            resource_counts[doc.resource_type] = resource_counts.get(doc.resource_type, 0) + 1
            project_counts[doc.project_name] = project_counts.get(doc.project_name, 0) + 1
        
        print("\n" + "-" * 40)
        print("Summary")
        print("-" * 40)
        
        print("\nDocuments by environment:")
        for env, count in sorted(env_counts.items()):
            print(f"  {env}: {count}")
        
        print("\nDocuments by resource type:")
        for rt, count in sorted(resource_counts.items()):
            print(f"  {rt}: {count}")
        
        print(f"\nUnique projects: {len(project_counts)}")
        for proj, count in sorted(project_counts.items())[:10]:  # Show first 10
            print(f"  {proj}: {count} resources")
        if len(project_counts) > 10:
            print(f"  ... and {len(project_counts) - 10} more projects")
        
        # Index documents
        if not args.dry_run:
            print("\n" + "-" * 40)
            print("Indexing documents...")
            print("-" * 40)
            indexer = get_indexer()
            results = indexer.index_documents(documents, batch_size=5)
            
            print()
            print(f"✅ Indexing complete!")
            print(f"   Success: {results['success']}")
            print(f"   Failed: {results['failed']}")
            
            # Show final stats
            doc_count = indexer.get_document_count()
            print(f"\nTotal documents in index: {doc_count}")
        else:
            print("\n" + "-" * 40)
            print("[DRY RUN] Skipping actual indexing")
            print("-" * 40)
            print("Run without --dry-run to index these documents")
        
        # Cleanup
        ado_client.close()
        
        print("\n✅ Done!")
        
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()