#!/usr/bin/env python3
# scripts/setup_azure_search.py
"""
Setup script for Azure AI Search index.

This script:
1. Creates the search index with the proper schema
2. Optionally indexes sample documents for testing

Usage:
    # Just create the index
    python scripts/setup_azure_search.py
    
    # Create index and force recreate if exists
    python scripts/setup_azure_search.py --recreate
    
    # Create index and add sample data
    python scripts/setup_azure_search.py --with-samples
"""

import sys
import argparse
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.rag import get_indexer, get_hcl_parser, HCLDocument
from src.utils.config import get_settings
from src.utils.logging import get_logger

logger = get_logger(__name__)


def create_sample_documents() -> list[HCLDocument]:
    """Create sample HCL documents for testing."""
    parser = get_hcl_parser()
    
    # Sample resource group HCL
    rg_content = '''
# Resource Group Configuration
locals {
  config = yamldecode(file("../variables.yaml"))
}

terraform {
  source = "git::https://dev.azure.com/RB-Group/IT_and_D_Project/_git/terraform_modules//resource_group?ref=v1.0.0"
}

inputs = {
  resource_group_name = "${local.config.project_name}-rg"
  location           = local.config.location
  tags               = local.config.tags
}
'''
    
    # Sample Key Vault HCL
    kv_content = '''
# Key Vault Configuration
locals {
  config = yamldecode(file("../variables.yaml"))
}

terraform {
  source = "git::https://dev.azure.com/RB-Group/IT_and_D_Project/_git/terraform_modules//key_vault?ref=v1.0.0"
}

dependency "resource_group" {
  config_path = "../sample-project-resourcegroup"
}

inputs = {
  key_vault_name      = "${local.config.project_name}-kv"
  resource_group_name = dependency.resource_group.outputs.name
  location           = local.config.location
  sku_name           = "standard"
}
'''
    
    # Sample OpenAI HCL
    openai_content = '''
# Azure OpenAI Configuration
locals {
  config = yamldecode(file("../variables.yaml"))
}

terraform {
  source = "git::https://dev.azure.com/RB-Group/IT_and_D_Project/_git/terraform_modules//azure_openai?ref=v1.0.0"
}

dependency "resource_group" {
  config_path = "../sample-project-resourcegroup"
}

dependency "keyvault" {
  config_path = "../sample-project-kv"
}

inputs = {
  openai_name         = "${local.config.project_name}-openai"
  resource_group_name = dependency.resource_group.outputs.name
  location           = local.config.location
  sku                = "S0"
}
'''
    
    documents = []
    
    # Parse sample documents
    samples = [
        ("terraform_modules_Azure/Dev/northeurope/sample-project/sample-project-resourcegroup/terragrunt.hcl", rg_content),
        ("terraform_modules_Azure/Dev/northeurope/sample-project/sample-project-kv/terragrunt.hcl", kv_content),
        ("terraform_modules_Azure/Dev/northeurope/sample-project/sample-project-openai-instance/terragrunt.hcl", openai_content),
    ]
    
    for file_path, content in samples:
        doc = parser.parse_file(
            file_path=file_path,
            content=content,
            last_modified="2024-11-11T10:30:00Z",
            commit_id="sample123"
        )
        if doc:
            documents.append(doc)
    
    return documents


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Setup Azure AI Search index")
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="Delete and recreate the index if it exists"
    )
    parser.add_argument(
        "--with-samples",
        action="store_true",
        help="Index sample documents for testing"
    )
    
    args = parser.parse_args()
    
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
    print("Azure AI Search Index Setup")
    print("=" * 60)
    print(f"Endpoint: {settings.azure_search.endpoint}")
    print(f"Index Name: {settings.azure_search.index_name}")
    print()
    
    try:
        # Get indexer
        indexer = get_indexer()
        
        # Create index
        print("Creating search index...")
        indexer.create_index(recreate=args.recreate)
        print("✅ Index created successfully!")
        print()
        
        # Index samples if requested
        if args.with_samples:
            print("Creating sample documents...")
            samples = create_sample_documents()
            print(f"Created {len(samples)} sample documents")
            
            print("Indexing sample documents...")
            results = indexer.index_documents(samples)
            print(f"✅ Indexed: {results['success']} success, {results['failed']} failed")
            print()
        
        # Show index stats
        doc_count = indexer.get_document_count()
        print(f"Total documents in index: {doc_count}")
        
        projects = indexer.get_all_projects()
        if projects:
            print(f"Projects: {', '.join(projects)}")
        
        print()
        print("✅ Setup complete!")
        
    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()