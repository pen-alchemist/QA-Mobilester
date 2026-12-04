from __future__ import annotations

import argparse
import os

import uvicorn

from .security import pairing_token


def main() -> None:
    parser = argparse.ArgumentParser(description="QA Mobilester authenticated Appium host bridge")
    parser.add_argument("--host", default=os.getenv("QA_MOBILESTER_HOST", "127.0.0.1"), help="Use 0.0.0.0 only for explicit mobile LAN pairing")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--show-token", action="store_true", help="Print the pairing token for mobile setup")
    args = parser.parse_args()
    token, created = pairing_token()
    if created or args.show_token:
        print(f"Pairing token: {token}")
    else:
        print("Pairing token already configured; restart with --show-token to display it.")
    print(f"Listening on http://{args.host}:{args.port}")
    uvicorn.run("qa_mobilester.bridge.api:create_app", factory=True, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
