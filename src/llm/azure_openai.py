# src/llm/azure_openai.py
"""
Azure OpenAI implementation of the LLM interface.

This module provides a concrete implementation of BaseLLM using Azure OpenAI.
It handles:
- Chat completions with GPT-4.1 (or any configured model)
- Tool/function calling
- Embeddings with text-embedding-3-large

The implementation is model-agnostic in design - switching to GPT-5
would only require changing the deployment name in configuration.
"""

import json
from typing import List, Optional

from openai import AzureOpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from src.llm.base import (
    BaseLLM,
    Message,
    LLMResponse,
    ToolCall,
    ToolDefinition
)
from src.utils.config import get_settings
from src.utils.logging import get_logger

logger = get_logger(__name__)


class AzureOpenAILLM(BaseLLM):
    """
    Azure OpenAI implementation of the LLM interface.
    
    This class wraps the Azure OpenAI SDK and provides a clean,
    model-agnostic interface for the rest of the application.
    
    Configuration is loaded from environment variables via Settings.
    
    Usage:
        from src.llm.azure_openai import AzureOpenAILLM
        
        llm = AzureOpenAILLM()
        
        response = llm.chat([
            Message.system("You are a helpful assistant."),
            Message.user("Hello!")
        ])
        print(response.text)
    """
    
    def __init__(self):
        """Initialize Azure OpenAI client."""
        settings = get_settings()
        
        # Validate settings
        if not settings.azure_openai.endpoint:
            raise ValueError("AZURE_OPENAI_ENDPOINT is not configured")
        if not settings.azure_openai.api_key:
            raise ValueError("AZURE_OPENAI_API_KEY is not configured")
        
        # Initialize the client
        self.client = AzureOpenAI(
            azure_endpoint=settings.azure_openai.endpoint,
            api_key=settings.azure_openai.api_key,
            api_version=settings.azure_openai.api_version
        )
        
        # Store deployment names
        self.chat_deployment = settings.azure_openai.chat_deployment
        self.embedding_deployment = settings.azure_openai.embedding_deployment
        
        logger.info(
            "Azure OpenAI client initialized",
            chat_model=self.chat_deployment,
            embedding_model=self.embedding_deployment
        )
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10)
    )
    def chat(self, messages: List[Message]) -> LLMResponse:
        """
        Send messages and get a response.
        
        Uses retry logic for resilience against transient failures.
        
        Args:
            messages: List of messages in the conversation
        
        Returns:
            LLMResponse with the assistant's reply
        """
        logger.debug(
            "Sending chat request",
            message_count=len(messages),
            deployment=self.chat_deployment
        )
        
        # Convert messages to API format
        api_messages = [msg.to_dict() for msg in messages]
        
        # Make the API call
        response = self.client.chat.completions.create(
            model=self.chat_deployment,
            messages=api_messages
        )
        
        # Extract the response
        choice = response.choices[0]
        
        result = LLMResponse(
            content=choice.message.content,
            finish_reason=choice.finish_reason,
            usage={
                "prompt_tokens": response.usage.prompt_tokens,
                "completion_tokens": response.usage.completion_tokens,
                "total_tokens": response.usage.total_tokens
            } if response.usage else None
        )
        
        logger.debug(
            "Chat response received",
            finish_reason=result.finish_reason,
            content_length=len(result.text) if result.content else 0
        )
        
        return result
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10)
    )
    def chat_with_tools(
        self,
        messages: List[Message],
        tools: List[ToolDefinition]
    ) -> LLMResponse:
        """
        Send messages with available tools.
        
        The LLM may respond with tool calls that need to be executed.
        
        Args:
            messages: List of messages in the conversation
            tools: List of available tools the LLM can call
        
        Returns:
            LLMResponse with either text content or tool calls
        """
        logger.debug(
            "Sending chat request with tools",
            message_count=len(messages),
            tool_count=len(tools),
            deployment=self.chat_deployment
        )
        
        # Convert messages to API format
        api_messages = [msg.to_dict() for msg in messages]
        
        # Convert tools to API format
        api_tools = [tool.to_dict() for tool in tools]
        
        # Make the API call
        response = self.client.chat.completions.create(
            model=self.chat_deployment,
            messages=api_messages,
            tools=api_tools if api_tools else None,
            tool_choice="auto" if api_tools else None
        )
        
        # Extract the response
        choice = response.choices[0]
        
        # Parse tool calls if present
        tool_calls = []
        if choice.message.tool_calls:
            for tc in choice.message.tool_calls:
                try:
                    arguments = json.loads(tc.function.arguments)
                except json.JSONDecodeError:
                    arguments = {}
                
                tool_calls.append(ToolCall(
                    id=tc.id,
                    name=tc.function.name,
                    arguments=arguments
                ))
        
        result = LLMResponse(
            content=choice.message.content,
            tool_calls=tool_calls,
            finish_reason=choice.finish_reason,
            usage={
                "prompt_tokens": response.usage.prompt_tokens,
                "completion_tokens": response.usage.completion_tokens,
                "total_tokens": response.usage.total_tokens
            } if response.usage else None
        )
        
        logger.debug(
            "Chat response received",
            finish_reason=result.finish_reason,
            tool_call_count=len(tool_calls),
            has_content=result.content is not None
        )
        
        return result
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10)
    )
    def embed(self, text: str) -> List[float]:
        """
        Generate embeddings for text.
        
        Args:
            text: Text to embed
        
        Returns:
            List of floats representing the embedding vector
        """
        logger.debug(
            "Generating embedding",
            text_length=len(text),
            deployment=self.embedding_deployment
        )
        
        response = self.client.embeddings.create(
            model=self.embedding_deployment,
            input=text
        )
        
        return response.data[0].embedding
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10)
    )
    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for multiple texts.
        
        More efficient than calling embed() multiple times.
        
        Args:
            texts: List of texts to embed
        
        Returns:
            List of embedding vectors
        """
        if not texts:
            return []
        
        logger.debug(
            "Generating batch embeddings",
            text_count=len(texts),
            deployment=self.embedding_deployment
        )
        
        response = self.client.embeddings.create(
            model=self.embedding_deployment,
            input=texts
        )
        
        # Sort by index to ensure correct order
        sorted_data = sorted(response.data, key=lambda x: x.index)
        return [item.embedding for item in sorted_data]


# Singleton instance
_llm_instance: Optional[AzureOpenAILLM] = None


def get_llm() -> AzureOpenAILLM:
    """
    Get the LLM instance (singleton).
    
    Usage:
        from src.llm.azure_openai import get_llm
        
        llm = get_llm()
        response = llm.chat([...])
    """
    global _llm_instance
    if _llm_instance is None:
        _llm_instance = AzureOpenAILLM()
    return _llm_instance
