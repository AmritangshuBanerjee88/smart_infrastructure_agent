# ui/app.py
"""
Streamlit UI for Infra-Agent MVP.

This provides a chat interface for users to interact with the
infrastructure provisioning agent.

Usage:
    streamlit run ui/app.py
"""

import streamlit as st
import requests
from typing import Optional
import time

# =============================================================================
# Configuration
# =============================================================================

API_BASE_URL = "http://127.0.0.1:8000/api"

# Page config
st.set_page_config(
    page_title="Infra-Agent - Infrastructure Provisioning",
    page_icon="🏗️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# =============================================================================
# Custom CSS
# =============================================================================

st.markdown("""
<style>
    /* Main container */
    .main {
        padding: 1rem;
    }
    
    /* Chat message styling */
    .user-message {
        background-color: #e3f2fd;
        padding: 1rem;
        border-radius: 10px;
        margin: 0.5rem 0;
        border-left: 4px solid #1976d2;
    }
    
    .assistant-message {
        background-color: #f5f5f5;
        padding: 1rem;
        border-radius: 10px;
        margin: 0.5rem 0;
        border-left: 4px solid #43a047;
    }
    
    /* Status indicators */
    .status-gathering {
        color: #1976d2;
    }
    
    .status-confirming {
        color: #ff9800;
    }
    
    .status-completed {
        color: #43a047;
    }
    
    .status-error {
        color: #d32f2f;
    }
    
    /* Sidebar styling */
    .sidebar-info {
        background-color: #f0f0f0;
        padding: 1rem;
        border-radius: 8px;
        margin-bottom: 1rem;
    }
    
    /* Hide Streamlit branding */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    
    /* Input area */
    .stTextInput > div > div > input {
        font-size: 16px;
    }
</style>
""", unsafe_allow_html=True)

# =============================================================================
# Helper Functions
# =============================================================================

def init_session_state():
    """Initialize session state variables."""
    if "session_id" not in st.session_state:
        st.session_state.session_id = None
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "current_step" not in st.session_state:
        st.session_state.current_step = "greeting"
    if "gathered_info" not in st.session_state:
        st.session_state.gathered_info = {}
    if "execution_result" not in st.session_state:
        st.session_state.execution_result = None


def start_new_session() -> bool:
    """Start a new chat session."""
    try:
        response = requests.post(f"{API_BASE_URL}/chat/start", timeout=30)
        response.raise_for_status()
        
        data = response.json()
        
        st.session_state.session_id = data["session_id"]
        st.session_state.messages = [
            {"role": "assistant", "content": data["message"]}
        ]
        st.session_state.current_step = data["current_step"]
        st.session_state.gathered_info = data.get("gathered_info", {})
        st.session_state.execution_result = None
        
        return True
        
    except requests.exceptions.ConnectionError:
        st.error("❌ Cannot connect to API server. Make sure it's running on http://127.0.0.1:8000")
        return False
    except Exception as e:
        st.error(f"❌ Error starting session: {e}")
        return False


def send_message(message: str) -> Optional[str]:
    """Send a message and get response."""
    try:
        payload = {
            "session_id": st.session_state.session_id,
            "message": message
        }
        
        response = requests.post(
            f"{API_BASE_URL}/chat",
            json=payload,
            timeout=60
        )
        response.raise_for_status()
        
        data = response.json()
        
        # Update session state
        st.session_state.session_id = data["session_id"]
        st.session_state.current_step = data["current_step"]
        st.session_state.gathered_info = data.get("gathered_info", {})
        st.session_state.execution_result = data.get("execution_result")
        
        return data["message"]
        
    except requests.exceptions.ConnectionError:
        st.error("❌ Lost connection to API server.")
        return None
    except Exception as e:
        st.error(f"❌ Error: {e}")
        return None


def check_api_health() -> bool:
    """Check if the API is healthy."""
    try:
        response = requests.get(f"{API_BASE_URL}/health", timeout=5)
        return response.status_code == 200
    except:
        return False


def get_step_display(step: str) -> tuple[str, str]:
    """Get display info for a workflow step."""
    step_info = {
        "greeting": ("👋", "Getting Started"),
        "gathering_info": ("📝", "Gathering Requirements"),
        "searching": ("🔍", "Searching Templates"),
        "confirming": ("✋", "Awaiting Confirmation"),
        "executing": ("⚙️", "Creating Infrastructure"),
        "completed": ("✅", "Completed"),
        "cancelled": ("❌", "Cancelled"),
        "error": ("⚠️", "Error"),
    }
    return step_info.get(step, ("❓", step))


# =============================================================================
# UI Components
# =============================================================================

def render_sidebar():
    """Render the sidebar with session info and controls."""
    with st.sidebar:
        st.title("🏗️ Infra-Agent")
        st.caption("AI-Powered Infrastructure Provisioning")
        
        st.divider()
        
        # Session Controls
        st.subheader("Session")
        
        col1, col2 = st.columns(2)
        with col1:
            if st.button("🔄 New Chat", use_container_width=True):
                if start_new_session():
                    st.rerun()
        
        with col2:
            if st.button("🗑️ Clear", use_container_width=True):
                st.session_state.clear()
                st.rerun()
        
        # Session Info
        if st.session_state.session_id:
            st.divider()
            st.subheader("Current Request")
            
            # Status
            icon, label = get_step_display(st.session_state.current_step)
            st.markdown(f"**Status:** {icon} {label}")
            
            # Gathered Info
            info = st.session_state.gathered_info
            if info:
                if info.get("project_name"):
                    st.markdown(f"**Project:** `{info['project_name']}`")
                if info.get("environment"):
                    st.markdown(f"**Environment:** {info['environment']}")
                if info.get("resource_types"):
                    resources = ", ".join(info["resource_types"])
                    st.markdown(f"**Resources:** {resources}")
                if info.get("region"):
                    st.markdown(f"**Region:** {info['region']}")
            
            # Execution Result
            result = st.session_state.execution_result
            if result and result.get("pr_url"):
                st.divider()
                st.subheader("✅ Created")
                
                if result.get("branch_url"):
                    st.markdown(f"🌿 [View Branch]({result['branch_url']})")
                if result.get("pr_url"):
                    st.markdown(f"🔀 [View PR #{result.get('pr_number', '')}]({result['pr_url']})")
        
        # API Status
        st.divider()
        st.subheader("System Status")
        
        if check_api_health():
            st.success("🟢 API Connected")
        else:
            st.error("🔴 API Disconnected")
            st.caption("Run: `python run_api.py`")
        
        # Help
        st.divider()
        with st.expander("ℹ️ How to Use"):
            st.markdown("""
            1. **Describe** what infrastructure you need
            2. **Answer** the agent's questions
            3. **Review** the proposed configuration
            4. **Confirm** to create the PR
            
            **Example requests:**
            - "I need infrastructure for an ML project"
            - "Set up a web application with container registry"
            - "Create a data engineering environment with Databricks"
            """)


def render_chat():
    """Render the chat interface."""
    st.title("Infrastructure Provisioning Assistant")
    
    # Check API connection
    if not check_api_health():
        st.warning("""
        ⚠️ **API server is not running!**
        
        Please start the API server in a separate terminal:
        ```bash
        python run_api.py
        ```
        
        Then refresh this page.
        """)
        return
    
    # Start session if needed
    if st.session_state.session_id is None:
        with st.spinner("Starting new session..."):
            if not start_new_session():
                return
    
    # Chat container
    chat_container = st.container()
    
    # Display messages
    with chat_container:
        for msg in st.session_state.messages:
            role = msg["role"]
            content = msg["content"]
            
            if role == "user":
                with st.chat_message("user", avatar="👤"):
                    st.markdown(content)
            else:
                with st.chat_message("assistant", avatar="🤖"):
                    st.markdown(content)
    
    # Input area
    if st.session_state.current_step not in ["completed", "cancelled"]:
        prompt = st.chat_input("Type your message...")
        
        if prompt:
            # Add user message to display
            st.session_state.messages.append({"role": "user", "content": prompt})
            
            # Display user message immediately
            with st.chat_message("user", avatar="👤"):
                st.markdown(prompt)
            
            # Get response
            with st.chat_message("assistant", avatar="🤖"):
                with st.spinner("Thinking..."):
                    response = send_message(prompt)
                
                if response:
                    st.markdown(response)
                    st.session_state.messages.append({"role": "assistant", "content": response})
            
            # Rerun to update sidebar
            st.rerun()
    
    else:
        # Session completed or cancelled
        st.divider()
        
        if st.session_state.current_step == "completed":
            st.success("✅ Infrastructure request completed successfully!")
            
            result = st.session_state.execution_result
            if result:
                col1, col2 = st.columns(2)
                with col1:
                    if result.get("branch_url"):
                        st.link_button("🌿 View Branch", result["branch_url"])
                with col2:
                    if result.get("pr_url"):
                        st.link_button("🔀 View Pull Request", result["pr_url"])
        
        st.info("Click **New Chat** in the sidebar to start another request.")


# =============================================================================
# Main App
# =============================================================================

def main():
    """Main application entry point."""
    # Initialize session state
    init_session_state()
    
    # Render UI
    render_sidebar()
    render_chat()


if __name__ == "__main__":
    main()