# src/rag/indexer.py
"""
Azure AI Search Indexer for Terraform templates.

This module handles:
- Creating the search index with the proper schema
- Indexing HCL documents with embeddings
- Syncing templates from Azure DevOps repository

The index schema is optimized for:
- Filtering by resource_type and environment
- Sorting by last_modified (recency)
- Semantic search using vector embeddings
"""

import time
from typing import List, Optional, Dict, Any
from datetime import datetime

from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    SearchIndex,
    SearchField,
    SearchFieldDataType,
    SimpleField,
    SearchableField,
    VectorSearch,
    HnswAlgorithmConfiguration,
    VectorSearchProfile,
    SearchFieldDataType,
)

from src.rag.hcl_parser import HCLDocument, get_hcl_parser
from src.llm import get_llm
from src.utils.config import get_settings
from src.utils.logging import get_logger

logger = get_logger(__name__)


class AzureSearchIndexer:
    """
    Manages the Azure AI Search index for Terraform templates.
    
    This class handles:
    - Creating/updating the search index schema
    - Indexing HCL documents with vector embeddings
    - Batch operations for efficiency
    
    Usage:
        indexer = AzureSearchIndexer()
        
        # Create the index (run once)
        indexer.create_index()
        
        # Index documents
        indexer.index_documents(hcl_documents)
    """
    
    # Embedding dimension for text-embedding-3-large
    EMBEDDING_DIMENSIONS = 3072
    
    def __init__(self):
        """Initialize the Azure Search clients."""
        settings = get_settings()
        
        # Validate settings
        if not settings.azure_search.endpoint:
            raise ValueError("AZURE_SEARCH_ENDPOINT is not configured")
        if not settings.azure_search.api_key:
            raise ValueError("AZURE_SEARCH_API_KEY is not configured")
        
        self.endpoint = settings.azure_search.endpoint
        self.index_name = settings.azure_search.index_name
        self.credential = AzureKeyCredential(settings.azure_search.api_key)
        
        # Initialize clients
        self.index_client = SearchIndexClient(
            endpoint=self.endpoint,
            credential=self.credential
        )
        
        self.search_client = SearchClient(
            endpoint=self.endpoint,
            index_name=self.index_name,
            credential=self.credential
        )
        
        # Get LLM for embeddings
        self.llm = get_llm()
        
        logger.info(
            "Azure Search Indexer initialized",
            endpoint=self.endpoint,
            index_name=self.index_name
        )
    
    def create_index(self, recreate: bool = False) -> None:
        """
        Create the search index with the proper schema.
        
        Args:
            recreate: If True, delete and recreate the index
        """
        logger.info(f"Creating search index: {self.index_name}")
        
        # Check if index exists
        try:
            existing_index = self.index_client.get_index(self.index_name)
            if existing_index:
                if recreate:
                    logger.warning(f"Deleting existing index: {self.index_name}")
                    self.index_client.delete_index(self.index_name)
                    time.sleep(2)  # Wait for deletion
                else:
                    logger.info(f"Index already exists: {self.index_name}")
                    return
        except Exception:
            pass  # Index doesn't exist
        
        # Define the index schema
        fields = [
            # Primary key
            SimpleField(
                name="id",
                type=SearchFieldDataType.String,
                key=True,
                filterable=True
            ),
            
            # File path (searchable for debugging)
            SearchableField(
                name="file_path",
                type=SearchFieldDataType.String,
                filterable=True
            ),
            
            # Project name (searchable and filterable)
            SearchableField(
                name="project_name",
                type=SearchFieldDataType.String,
                filterable=True,
                facetable=True
            ),
            
            # Resource type (critical for filtering)
            SimpleField(
                name="resource_type",
                type=SearchFieldDataType.String,
                filterable=True,
                facetable=True
            ),
            
            # Environment (Dev/QA/Prod)
            SimpleField(
                name="environment",
                type=SearchFieldDataType.String,
                filterable=True,
                facetable=True
            ),
            
            # Region
            SimpleField(
                name="region",
                type=SearchFieldDataType.String,
                filterable=True
            ),
            
            # Dependencies (collection of strings)
            SimpleField(
                name="dependencies",
                type=SearchFieldDataType.Collection(SearchFieldDataType.String),
                filterable=True
            ),
            
            # Variables used (collection of strings)
            SimpleField(
                name="variables_used",
                type=SearchFieldDataType.Collection(SearchFieldDataType.String),
                filterable=False
            ),
            
            # Full HCL content (searchable)
            SearchableField(
                name="content",
                type=SearchFieldDataType.String
            ),
            
            # Vector embedding for semantic search
            SearchField(
                name="content_vector",
                type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                searchable=True,
                vector_search_dimensions=self.EMBEDDING_DIMENSIONS,
                vector_search_profile_name="default-profile"
            ),
            
            # Last modified timestamp (for recency sorting)
            SimpleField(
                name="last_modified",
                type=SearchFieldDataType.DateTimeOffset,
                filterable=True,
                sortable=True  # Critical for "most recent" sorting
            ),
            
            # Commit ID for reference
            SimpleField(
                name="commit_id",
                type=SearchFieldDataType.String,
                filterable=True
            )
        ]
        
        # Configure vector search
        vector_search = VectorSearch(
            algorithms=[
                HnswAlgorithmConfiguration(
                    name="default-algorithm"
                )
            ],
            profiles=[
                VectorSearchProfile(
                    name="default-profile",
                    algorithm_configuration_name="default-algorithm"
                )
            ]
        )
        
        # Create the index
        index = SearchIndex(
            name=self.index_name,
            fields=fields,
            vector_search=vector_search
        )
        
        self.index_client.create_index(index)
        logger.info(f"Search index created: {self.index_name}")
    
    def index_document(self, doc: HCLDocument) -> bool:
        """
        Index a single HCL document.
        
        Args:
            doc: The HCL document to index
        
        Returns:
            True if successful, False otherwise
        """
        try:
            # Generate embedding for the content
            # We embed a summary of the document for better semantic matching
            embed_text = self._create_embed_text(doc)
            embedding = self.llm.embed(embed_text)
            
            # Prepare the document for indexing
            search_doc = {
                "id": doc.id,
                "file_path": doc.file_path,
                "project_name": doc.project_name,
                "resource_type": doc.resource_type,
                "environment": doc.environment,
                "region": doc.region,
                "dependencies": doc.dependencies,
                "variables_used": doc.variables_used,
                "content": doc.content,
                "content_vector": embedding,
                "last_modified": doc.last_modified,
                "commit_id": doc.commit_id
            }
            
            # Upload to index
            result = self.search_client.upload_documents([search_doc])
            
            if result[0].succeeded:
                logger.debug(f"Indexed document: {doc.id}")
                return True
            else:
                logger.error(f"Failed to index document: {doc.id} - {result[0].error_message}")
                return False
                
        except Exception as e:
            logger.error(f"Error indexing document {doc.id}: {e}")
            return False
    
    def index_documents(self, docs: List[HCLDocument], batch_size: int = 10) -> Dict[str, int]:
        """
        Index multiple HCL documents in batches.
        
        Args:
            docs: List of HCL documents to index
            batch_size: Number of documents per batch (for embedding API)
        
        Returns:
            Dictionary with success and failure counts
        """
        results = {"success": 0, "failed": 0}
        
        if not docs:
            logger.warning("No documents to index")
            return results
        
        logger.info(f"Indexing {len(docs)} documents in batches of {batch_size}")
        
        # Process in batches
        for i in range(0, len(docs), batch_size):
            batch = docs[i:i + batch_size]
            
            try:
                # Generate embeddings for the batch
                embed_texts = [self._create_embed_text(doc) for doc in batch]
                embeddings = self.llm.embed_batch(embed_texts)
                
                # Prepare documents for indexing
                search_docs = []
                for doc, embedding in zip(batch, embeddings):
                    search_docs.append({
                        "id": doc.id,
                        "file_path": doc.file_path,
                        "project_name": doc.project_name,
                        "resource_type": doc.resource_type,
                        "environment": doc.environment,
                        "region": doc.region,
                        "dependencies": doc.dependencies,
                        "variables_used": doc.variables_used,
                        "content": doc.content,
                        "content_vector": embedding,
                        "last_modified": doc.last_modified,
                        "commit_id": doc.commit_id
                    })
                
                # Upload batch
                upload_results = self.search_client.upload_documents(search_docs)
                
                # Count results
                for result in upload_results:
                    if result.succeeded:
                        results["success"] += 1
                    else:
                        results["failed"] += 1
                        logger.error(f"Failed to index: {result.key} - {result.error_message}")
                
                logger.info(f"Indexed batch {i // batch_size + 1}: {len(batch)} documents")
                
                # Small delay to avoid rate limiting
                time.sleep(0.5)
                
            except Exception as e:
                logger.error(f"Error indexing batch: {e}")
                results["failed"] += len(batch)
        
        logger.info(f"Indexing complete: {results['success']} success, {results['failed']} failed")
        return results
    
    def _create_embed_text(self, doc: HCLDocument) -> str:
        """
        Create text for embedding that captures the document's essence.
        
        We create a summary that includes:
        - Resource type and project name
        - Environment and region
        - Dependencies
        - First part of the content
        
        This gives better semantic matching than embedding the raw HCL.
        """
        parts = [
            f"Terraform resource: {doc.resource_type}",
            f"Project: {doc.project_name}",
            f"Environment: {doc.environment}",
            f"Region: {doc.region}",
        ]
        
        if doc.dependencies:
            parts.append(f"Dependencies: {', '.join(doc.dependencies)}")
        
        if doc.variables_used:
            parts.append(f"Variables: {', '.join(doc.variables_used)}")
        
        # Add first 500 chars of content for context
        content_preview = doc.content[:500] if doc.content else ""
        if content_preview:
            parts.append(f"Content: {content_preview}")
        
        return "\n".join(parts)
    
    def delete_index(self) -> None:
        """Delete the search index."""
        try:
            self.index_client.delete_index(self.index_name)
            logger.info(f"Deleted index: {self.index_name}")
        except Exception as e:
            logger.error(f"Error deleting index: {e}")
    
    def get_document_count(self) -> int:
        """Get the number of documents in the index."""
        try:
            results = self.search_client.search(search_text="*", top=0, include_total_count=True)
            return results.get_count() or 0
        except Exception as e:
            logger.error(f"Error getting document count: {e}")
            return 0
    
    def get_all_projects(self) -> List[str]:
        """Get a list of all unique project names in the index."""
        try:
            results = self.search_client.search(
                search_text="*",
                facets=["project_name"],
                top=0
            )
            
            # Extract facet values
            facets = results.get_facets()
            if facets and "project_name" in facets:
                return [f["value"] for f in facets["project_name"]]
            return []
        except Exception as e:
            logger.error(f"Error getting projects: {e}")
            return []


# Singleton instance
_indexer_instance: Optional[AzureSearchIndexer] = None


def get_indexer() -> AzureSearchIndexer:
    """
    Get the Azure Search Indexer instance (singleton).
    
    Usage:
        from src.rag.indexer import get_indexer
        
        indexer = get_indexer()
        indexer.create_index()
    """
    global _indexer_instance
    if _indexer_instance is None:
        _indexer_instance = AzureSearchIndexer()
    return _indexer_instance
