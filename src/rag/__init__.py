# src/rag/__init__.py
"""
RAG (Retrieval-Augmented Generation) module for Infra-Agent MVP.

This module provides:
- HCL parsing with metadata extraction
- Azure AI Search indexing
- Template search with filtering and recency sorting

Usage:
    # Parsing HCL files
    from src.rag import get_hcl_parser
    parser = get_hcl_parser()
    doc = parser.parse_file(file_path, content, last_modified, commit_id)
    
    # Indexing templates
    from src.rag import get_indexer
    indexer = get_indexer()
    indexer.create_index()
    indexer.index_documents(docs)
    
    # Searching templates
    from src.rag import get_search_service
    search = get_search_service()
    results = search.search_templates(["openai-instance"], "Dev")
"""

from src.rag.hcl_parser import HCLDocument, HCLParser, get_hcl_parser
from src.rag.indexer import AzureSearchIndexer, get_indexer
from src.rag.search import (
    TemplateSearchResult,
    ProjectTemplates,
    TemplateSearchService,
    get_search_service
)

__all__ = [
    # HCL Parser
    "HCLDocument",
    "HCLParser",
    "get_hcl_parser",
    
    # Indexer
    "AzureSearchIndexer",
    "get_indexer",
    
    # Search
    "TemplateSearchResult",
    "ProjectTemplates",
    "TemplateSearchService",
    "get_search_service"
]