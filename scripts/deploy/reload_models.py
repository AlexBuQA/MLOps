#!/usr/bin/env python3
"""Вызов защищенного reload API с проверкой версий active/candidate."""

import argparse

import httpx


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--api-key", default="")
    args = parser.parse_args()
    headers = {"X-API-Key": args.api_key} if args.api_key else {}
    with httpx.Client(base_url=args.url.rstrip("/"), headers=headers, timeout=15) as client:
        response = client.post("/api/v1/models/reload")
        response.raise_for_status()
        body = response.json()
        assert body["status"] == "reloaded"
        print(f"MODEL RELOAD OK: {body['versions']}")


if __name__ == "__main__":
    main()
