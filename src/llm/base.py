# src/llm/base.py
"""
Base LLM interface for model-agnostic design.

This module defines abstract interfaces that any LLM provider must implement.
The design intentionally avoids model-specific parameters like temperature,
top_p, etc., making it future-proof for GPT-5 and beyond.

Key Design Decisions:
- No temperature, top_p, or other model-specific parameters in the interface
- These can be configured at the implementation level if needed
- Keeps the agent code clean and model-independent
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
from enum import Enum


class MessageRole(str, Enum):
    """Valid roles for chat messages."""
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


@dataclass
class Message:
    """
    Represents a chat message.
    
    Attributes:
        role: Who sent the message (system, user, assistant, tool)
        content: The message text
        name: Optional name for tool messages
        tool_call_id: Optional ID linking to a tool call
    """
    role: MessageRole
    content: str
    name: Optional[str] = None
    tool_call_id: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API calls."""
        result = {
            "role": self.role.value if isinstance(self.role, MessageRole) else self.role,
            "content": self.content
        }
        if self.name:
            result["name"] = self.name
        if self.tool_call_id:
            result["tool_call_id"] = self.tool_call_id
        return result
    
    @classmethod
    def system(cls, content: str) -> "Message":
        """Create a system message."""
        return cls(role=MessageRole.SYSTEM, content=content)
    
    @classmethod
    def user(cls, content: str) -> "Message":
        """Create a user message."""
        return cls(role=MessageRole.USER, content=content)
    
    @classmethod
    def assistant(cls, content: str) -> "Message":
        """Create an assistant message."""
        return cls(role=MessageRole.ASSISTANT, content=content)


@dataclass
class ToolCall:
    """
    Represents a tool/function call from the LLM.
    
    Attributes:
        id: Unique identifier for this tool call
        name: Name of the tool/function to call
        arguments: Arguments to pass to the tool (as dict)
    """
    id: str
    name: str
    arguments: Dict[str, Any]


@dataclass
class LLMResponse:
    """
    Response from an LLM call.
    
    Attributes:
        content: Text response (may be None if tool calls are present)
        tool_calls: List of tool calls (may be empty)
        finish_reason: Why the response ended (stop, tool_calls, length, etc.)
        usage: Token usage information
    """
    content: Optional[str] = None
    tool_calls: List[ToolCall] = field(default_factory=list)
    finish_reason: Optional[str] = None
    usage: Optional[Dict[str, int]] = None
    
    @property
    def has_tool_calls(self) -> bool:
        """Check if response contains tool calls."""
        return len(self.tool_calls) > 0
    
    @property
    def text(self) -> str:
        """Get text content, returning empty string if None."""
        return self.content or ""


@dataclass
class ToolDefinition:
    """
    Definition of a tool that the LLM can call.
    
    Attributes:
        name: Tool name (must be unique)
        description: What the tool does
        parameters: JSON schema for the tool's parameters
    """
    name: str
    description: str
    parameters: Dict[str, Any]
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to OpenAI-compatible tool definition."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters
            }
        }


class BaseLLM(ABC):
    """
    Abstract base class for LLM providers.
    
    All LLM implementations must inherit from this class and implement
    the abstract methods. This ensures a consistent interface across
    different providers (Azure OpenAI, OpenAI, Anthropic, etc.).
    
    Design Philosophy:
    - Keep the interface simple and model-agnostic
    - No temperature, top_p, or other tuning parameters in method signatures
    - Implementations can handle these internally via configuration
    - This makes it easy to swap models (e.g., GPT-4.1 → GPT-5)
    
    Usage:
        llm = AzureOpenAILLM()  # or any other implementation
        
        # Simple chat
        response = llm.chat([
            Message.system("You are a helpful assistant."),
            Message.user("Hello!")
        ])
        print(response.text)
        
        # Chat with tools
        response = llm.chat_with_tools(messages, tools)
        if response.has_tool_calls:
            for tool_call in response.tool_calls:
                result = execute_tool(tool_call)
    """
    
    @abstractmethod
    def chat(self, messages: List[Message]) -> LLMResponse:
        """
        Send messages and get a response.
        
        Args:
            messages: List of messages in the conversation
        
        Returns:
            LLMResponse with the assistant's reply
        """
        pass
    
    @abstractmethod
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
        pass
    
    @abstractmethod
    def embed(self, text: str) -> List[float]:
        """
        Generate embeddings for text.
        
        Args:
            text: Text to embed
        
        Returns:
            List of floats representing the embedding vector
        """
        pass
    
    @abstractmethod
    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for multiple texts.
        
        More efficient than calling embed() multiple times.
        
        Args:
            texts: List of texts to embed
        
        Returns:
            List of embedding vectors
        """
        pass