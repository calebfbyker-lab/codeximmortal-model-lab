"""Run the SAM local control plane on loopback.

Requires the api extra: python -m pip install -e ".[api]"
"""
import uvicorn

if __name__ == "__main__":
    uvicorn.run("sam.api.app:app", host="127.0.0.1", port=8765, log_level="info")
