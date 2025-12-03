# src/llm/__init__.py
"""
LLM module for Infra-Agent MVP.

Provides a model-agnostic interface for language models.

Usage:
    from src.llm import get_llm, Message
    
    llm = get_llm()
    response = llm.chat([
        Message.system("You are a helpful assistant."),
        Message.user("Hello!")
    ])
    print(response.text)
"""

from src.llm.base import (
    BaseLLM,
    Message,
    MessageRole,
    LLMResponse,
    ToolCall,
    ToolDefinition
)
from src.llm.azure_openai import AzureOpenAILLM, get_llm

__all__ = [
    "BaseLLM",
    "Message",
    "MessageRole", 
    "LLMResponse",
    "ToolCall",
    "ToolDefinition",
    "AzureOpenAILLM",
    "get_llm"
]