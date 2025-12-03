#!/usr/bin/env python3
# run_api.py
"""
Run the FastAPI server.

Usage:
    python run_api.py
    
    # Or with custom port
    python run_api.py --port 8080
    
    # With auto-reload for development
    python run_api.py --reload
"""

import argparse
import uvicorn


def main():
    parser = argparse.ArgumentParser(description="Run the Infra-Agent API server")
    parser.add_argument(
        "--host",
        type=str,
        default="127.0.0.1",
        help="Host to bind to (default: 127.0.0.1)"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port to bind to (default: 8000)"
    )
    parser.add_argument(
        "--reload",
        action="store_true",
        help="Enable auto-reload for development"
    )
    
    args = parser.parse_args()
    
    print("=" * 60)
    print("Infra-Agent API Server")
    print("=" * 60)
    print(f"Starting server at http://{args.host}:{args.port}")
    print(f"API Documentation: http://{args.host}:{args.port}/docs")
    print(f"Health Check: http://{args.host}:{args.port}/api/health")
    print("=" * 60)
    print()
    
    uvicorn.run(
        "src.api.main:app",
        host=args.host,
        port=args.port,
        reload=args.reload
    )


if __name__ == "__main__":
    main()