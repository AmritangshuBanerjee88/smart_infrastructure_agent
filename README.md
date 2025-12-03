# Infra-Agent MVP

An AI-powered infrastructure provisioning assistant that helps business users request Azure cloud infrastructure through natural conversation.

## 🌟 Features

- **Conversational Interface**: Chat with an AI agent to describe your infrastructure needs
- **Intelligent Suggestions**: Get recommendations based on your use case
- **Template-Based**: Uses existing infrastructure as templates for consistency
- **Automated PR Creation**: Creates branches and pull requests automatically
- **DevOps Integration**: Seamlessly integrates with Azure DevOps

## 🏗️ Architecture

┌─────────────────┐ ┌─────────────────┐ ┌─────────────────┐
│ Streamlit UI │────▶│ FastAPI │────▶│ LangGraph │
│ (Frontend) │ │ (Backend) │ │ Agents │
└─────────────────┘ └─────────────────┘ └─────────────────┘
│
┌───────────────────────────────┼───────────────────────────────┐
│ │ │
▼ ▼ ▼
┌─────────────────┐ ┌─────────────────┐ ┌─────────────────┐
│ Azure OpenAI │ │ Azure AI │ │ Azure DevOps │
│ (LLM) │ │ Search (RAG) │ │ (Git/PR) │
└─────────────────┘ └─────────────────┘ └─────────────────┘


## 🚀 Quick Start

### 1. Prerequisites

- Python 3.9+
- Azure OpenAI access
- Azure AI Search instance
- Azure DevOps repository with Terraform templates

### 2. Installation

```bash
# Clone the repository
git clone <repo-url>
cd infra-agent-mvp

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Create the search index and index your templates
python scripts/setup_azure_search.py --with-samples

# Or index from your actual repository
python scripts/index_templates.py --branch "your-branch" --base-path "/your/path"