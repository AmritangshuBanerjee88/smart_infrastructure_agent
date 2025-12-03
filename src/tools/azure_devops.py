# src/tools/azure_devops.py
"""
Azure DevOps API client for Git operations.

This module provides tools for:
- Creating feature branches
- Pushing files to branches (handles both new and existing paths)
- Creating pull requests

All operations use the Azure DevOps REST API with PAT authentication.
"""

import base64
from typing import Dict, Any, List, Optional
from datetime import datetime

import httpx

from src.utils.config import get_settings
from src.utils.logging import get_logger

logger = get_logger(__name__)


class AzureDevOpsClient:
    """
    Client for Azure DevOps Git operations.
    
    Provides methods to:
    - Create branches from a base branch
    - Push files (create/update) to a branch
    - Create pull requests
    
    Handles edge cases like:
    - Adding files to existing folders
    - Updating existing files
    - Creating nested folder structures
    """
    
    def __init__(self):
        """Initialize the Azure DevOps client."""
        settings = get_settings()
        
        self.org_url = settings.azure_devops.org_url.rstrip('/')
        self.project = settings.azure_devops.project
        self.repo_name = settings.azure_devops.repo_name
        self.base_branch = settings.azure_devops.base_branch
        
        # Create auth header from PAT
        pat = settings.azure_devops.pat
        auth_string = base64.b64encode(f":{pat}".encode()).decode()
        self.headers = {
            "Authorization": f"Basic {auth_string}",
            "Content-Type": "application/json"
        }
        
        self.client = httpx.Client(timeout=60.0)
        
        # Get repository ID
        self.repo_id = self._get_repository_id()
        
        logger.info(
            "Azure DevOps client initialized",
            org=self.org_url,
            project=self.project,
            repo=self.repo_name,
            base_branch=self.base_branch
        )
    
    def _get_repository_id(self) -> str:
        """Get the repository ID."""
        url = f"{self.org_url}/{self.project}/_apis/git/repositories/{self.repo_name}?api-version=7.0"
        
        response = self.client.get(url, headers=self.headers)
        response.raise_for_status()
        
        return response.json()["id"]
    
    def _get_branch_ref(self, branch_name: str) -> Optional[str]:
        """
        Get the object ID of a branch.
        
        Args:
            branch_name: Branch name (without refs/heads/)
        
        Returns:
            Object ID of the branch, or None if not found
        """
        url = (
            f"{self.org_url}/{self.project}/_apis/git/repositories/"
            f"{self.repo_id}/refs?filter=heads/{branch_name}&api-version=7.0"
        )
        
        response = self.client.get(url, headers=self.headers)
        response.raise_for_status()
        
        refs = response.json().get("value", [])
        if refs:
            return refs[0].get("objectId")
        return None
    
    def _check_path_exists(self, branch_name: str, path: str) -> bool:
        """
        Check if a path exists in the repository.
        
        Args:
            branch_name: Branch to check
            path: Path to check (file or folder)
        
        Returns:
            True if path exists, False otherwise
        """
        url = (
            f"{self.org_url}/{self.project}/_apis/git/repositories/"
            f"{self.repo_id}/items"
        )
        
        params = {
            "path": path,
            "versionDescriptor.version": branch_name,
            "versionDescriptor.versionType": "branch",
            "api-version": "7.0"
        }
        
        try:
            response = self.client.get(url, headers=self.headers, params=params)
            return response.status_code == 200
        except Exception:
            return False
    
    def _get_existing_files_in_path(self, branch_name: str, folder_path: str) -> List[str]:
        """
        Get list of existing files in a folder.
        
        Args:
            branch_name: Branch to check
            folder_path: Folder path to list
        
        Returns:
            List of file paths in the folder
        """
        url = (
            f"{self.org_url}/{self.project}/_apis/git/repositories/"
            f"{self.repo_id}/items"
        )
        
        params = {
            "scopePath": folder_path,
            "recursionLevel": "Full",
            "versionDescriptor.version": branch_name,
            "versionDescriptor.versionType": "branch",
            "api-version": "7.0"
        }
        
        try:
            response = self.client.get(url, headers=self.headers, params=params)
            if response.status_code == 200:
                items = response.json().get("value", [])
                return [
                    item["path"] for item in items 
                    if item.get("gitObjectType") == "blob"
                ]
        except Exception as e:
            logger.debug(f"Error listing files in {folder_path}: {e}")
        
        return []
    
    def create_branch(self, branch_name: str) -> Dict[str, Any]:
        """
        Create a new branch from the base branch.
        
        Args:
            branch_name: Name of the new branch (e.g., "feature/my-infra")
        
        Returns:
            Dict with success status, branch URL, and any error
        """
        logger.info(f"Creating branch: {branch_name}")
        
        try:
            # Get the base branch's latest commit
            base_ref = self._get_branch_ref(self.base_branch)
            
            if not base_ref:
                return {
                    "success": False,
                    "error": f"Base branch '{self.base_branch}' not found"
                }
            
            # Check if branch already exists
            existing_ref = self._get_branch_ref(branch_name)
            if existing_ref:
                logger.warning(f"Branch {branch_name} already exists")
                branch_url = (
                    f"{self.org_url}/{self.project}/_git/{self.repo_name}"
                    f"?version=GB{branch_name.replace('/', '%2F')}"
                )
                return {
                    "success": True,
                    "url": branch_url,
                    "message": "Branch already exists"
                }
            
            # Create the new branch
            url = f"{self.org_url}/{self.project}/_apis/git/repositories/{self.repo_id}/refs?api-version=7.0"
            
            payload = [
                {
                    "name": f"refs/heads/{branch_name}",
                    "oldObjectId": "0000000000000000000000000000000000000000",
                    "newObjectId": base_ref
                }
            ]
            
            response = self.client.post(url, headers=self.headers, json=payload)
            response.raise_for_status()
            
            result = response.json()
            
            if result.get("value") and result["value"][0].get("success"):
                branch_url = (
                    f"{self.org_url}/{self.project}/_git/{self.repo_name}"
                    f"?version=GB{branch_name.replace('/', '%2F')}"
                )
                logger.info(f"Branch created: {branch_name}")
                return {
                    "success": True,
                    "url": branch_url
                }
            else:
                error_msg = result.get("value", [{}])[0].get("customMessage", "Unknown error")
                return {
                    "success": False,
                    "error": error_msg
                }
                
        except Exception as e:
            logger.error(f"Error creating branch: {e}")
            return {
                "success": False,
                "error": str(e)
            }
    
    def push_files(
        self,
        branch_name: str,
        files: List[Dict[str, str]],
        commit_message: str
    ) -> Dict[str, Any]:
        """
        Push files to a branch.
        
        Automatically detects whether each file is new or existing and uses
        the appropriate change type (add vs edit).
        
        Args:
            branch_name: Target branch name
            files: List of dicts with "path" and "content" keys
            commit_message: Commit message
        
        Returns:
            Dict with success status and any error
        """
        logger.info(f"Pushing {len(files)} files to {branch_name}")
        
        try:
            # Get the current branch ref
            branch_ref = self._get_branch_ref(branch_name)
            
            if not branch_ref:
                return {
                    "success": False,
                    "error": f"Branch '{branch_name}' not found"
                }
            
            # Check which files already exist
            existing_files = set()
            for file in files:
                path = file["path"]
                if not path.startswith("/"):
                    path = "/" + path
                if self._check_path_exists(branch_name, path):
                    existing_files.add(path)
            
            logger.debug(f"Existing files: {existing_files}")
            
            # Build the changes array with correct change types
            changes = []
            for file in files:
                path = file["path"]
                if not path.startswith("/"):
                    path = "/" + path
                
                # Use "edit" for existing files, "add" for new files
                change_type = "edit" if path in existing_files else "add"
                
                changes.append({
                    "changeType": change_type,
                    "item": {
                        "path": path
                    },
                    "newContent": {
                        "content": file["content"],
                        "contentType": "rawtext"
                    }
                })
                
                logger.debug(f"File {path}: changeType={change_type}")
            
            # Create the push
            url = f"{self.org_url}/{self.project}/_apis/git/repositories/{self.repo_id}/pushes?api-version=7.0"
            
            payload = {
                "refUpdates": [
                    {
                        "name": f"refs/heads/{branch_name}",
                        "oldObjectId": branch_ref
                    }
                ],
                "commits": [
                    {
                        "comment": commit_message,
                        "changes": changes
                    }
                ]
            }
            
            response = self.client.post(url, headers=self.headers, json=payload)
            
            # Handle specific error cases
            if response.status_code == 409:
                error_data = response.json()
                error_message = str(error_data)
                
                # Check if it's a "file already exists" error
                if "already exists" in error_message.lower():
                    logger.warning("Some files already exist, retrying with edit mode")
                    
                    # Retry with all files as "edit"
                    for change in changes:
                        change["changeType"] = "edit"
                    
                    # Need to get fresh ref after failed push attempt
                    branch_ref = self._get_branch_ref(branch_name)
                    payload["refUpdates"][0]["oldObjectId"] = branch_ref
                    
                    response = self.client.post(url, headers=self.headers, json=payload)
                
                # Check if it's a "path not found" error (file doesn't exist for edit)
                elif "path" in error_message.lower() and "not found" in error_message.lower():
                    logger.warning("Some files don't exist, retrying with add mode")
                    
                    # Retry with all files as "add"
                    for change in changes:
                        change["changeType"] = "add"
                    
                    branch_ref = self._get_branch_ref(branch_name)
                    payload["refUpdates"][0]["oldObjectId"] = branch_ref
                    
                    response = self.client.post(url, headers=self.headers, json=payload)
            
            # Check final response
            if response.status_code in [200, 201]:
                logger.info(f"Successfully pushed {len(files)} files")
                return {
                    "success": True,
                    "files_pushed": len(files)
                }
            else:
                error_msg = response.text[:500]
                logger.error(f"Push failed: {response.status_code} - {error_msg}")
                return {
                    "success": False,
                    "error": f"Push failed: {response.status_code} - {error_msg}"
                }
            
        except Exception as e:
            logger.error(f"Error pushing files: {e}")
            return {
                "success": False,
                "error": str(e)
            }
    
    def create_pull_request(
        self,
        source_branch: str,
        title: str,
        description: str,
        target_branch: Optional[str] = None,
        reviewers: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Create a pull request.
        
        Args:
            source_branch: Source branch name
            title: PR title
            description: PR description
            target_branch: Target branch (defaults to base_branch)
            reviewers: List of reviewer IDs or emails (optional)
        
        Returns:
            Dict with success status, PR number, URL, and any error
        """
        logger.info(f"Creating PR: {source_branch} -> {target_branch or self.base_branch}")
        
        try:
            target = target_branch or self.base_branch
            
            # Check if PR already exists
            existing_pr = self._get_existing_pr(source_branch, target)
            if existing_pr:
                logger.info(f"PR already exists: #{existing_pr['pullRequestId']}")
                pr_url = (
                    f"{self.org_url}/{self.project}/_git/{self.repo_name}"
                    f"/pullrequest/{existing_pr['pullRequestId']}"
                )
                return {
                    "success": True,
                    "pr_number": existing_pr["pullRequestId"],
                    "url": pr_url,
                    "message": "PR already exists"
                }
            
            url = f"{self.org_url}/{self.project}/_apis/git/repositories/{self.repo_id}/pullrequests?api-version=7.0"
            
            payload = {
                "sourceRefName": f"refs/heads/{source_branch}",
                "targetRefName": f"refs/heads/{target}",
                "title": title,
                "description": description,
                "isDraft": False
            }
            
            response = self.client.post(url, headers=self.headers, json=payload)
            response.raise_for_status()
            
            result = response.json()
            
            pr_id = result.get("pullRequestId")
            pr_url = (
                f"{self.org_url}/{self.project}/_git/{self.repo_name}"
                f"/pullrequest/{pr_id}"
            )
            
            logger.info(f"PR created: #{pr_id}")
            
            return {
                "success": True,
                "pr_number": pr_id,
                "url": pr_url
            }
            
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 409:
                error_data = e.response.json()
                if "TF401179" in str(error_data):
                    logger.warning("Active PR already exists for this branch")
                    return {
                        "success": False,
                        "error": "A pull request already exists for this branch"
                    }
            
            logger.error(f"Error creating PR: {e}")
            return {
                "success": False,
                "error": str(e)
            }
            
        except Exception as e:
            logger.error(f"Error creating PR: {e}")
            return {
                "success": False,
                "error": str(e)
            }
    
    def _get_existing_pr(self, source_branch: str, target_branch: str) -> Optional[Dict]:
        """Check if a PR already exists for this branch combination."""
        url = (
            f"{self.org_url}/{self.project}/_apis/git/repositories/"
            f"{self.repo_id}/pullrequests?api-version=7.0"
            f"&searchCriteria.sourceRefName=refs/heads/{source_branch}"
            f"&searchCriteria.targetRefName=refs/heads/{target_branch}"
            f"&searchCriteria.status=active"
        )
        
        try:
            response = self.client.get(url, headers=self.headers)
            if response.status_code == 200:
                prs = response.json().get("value", [])
                if prs:
                    return prs[0]
        except Exception as e:
            logger.debug(f"Error checking existing PRs: {e}")
        
        return None
    
    def close(self):
        """Close the HTTP client."""
        self.client.close()


# Singleton instance
_client_instance: Optional[AzureDevOpsClient] = None


def get_devops_client() -> AzureDevOpsClient:
    """
    Get the Azure DevOps client instance (singleton).
    """
    global _client_instance
    if _client_instance is None:
        _client_instance = AzureDevOpsClient()
    return _client_instance


def reset_devops_client():
    """Reset the client instance (useful after config changes)."""
    global _client_instance
    if _client_instance:
        _client_instance.close()
    _client_instance = None