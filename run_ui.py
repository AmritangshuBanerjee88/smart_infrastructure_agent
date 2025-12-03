#!/usr/bin/env python3
# run_ui.py
"""
Run the Streamlit UI.

Usage:
    python run_ui.py
    
    # Or directly with streamlit
    streamlit run ui/app.py
"""

import subprocess
import sys


def main():
    print("=" * 60)
    print("Infra-Agent UI")
    print("=" * 60)
    print()
    print("Starting Streamlit UI...")
    print("Make sure the API server is running: python run_api.py")
    print()
    print("=" * 60)
    
    # Run streamlit
    subprocess.run([
        sys.executable, "-m", "streamlit", "run",
        "ui/app.py",
        "--server.port", "8501",
        "--server.address", "127.0.0.1",
        "--browser.gatherUsageStats", "false"
    ])


if __name__ == "__main__":
    main()