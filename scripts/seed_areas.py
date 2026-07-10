"""Seed the starter set of areas. Idempotent — safe to run repeatedly.

Usage (from the repo root):  python -m scripts.seed_areas
"""
from __future__ import annotations

from app.db import connect, init_db
from app.categories import create_area

# The default `inbox` area MUST exist — resolve_area() falls back to it.
STARTER_AREAS = [
    ("inbox", "Inbox", []),
    ("family", "Family", ["relatives", "kids"]),
    ("health", "Health", ["fitness", "medical", "doctor"]),
    ("home", "Home", ["house", "diy"]),
    ("finance", "Finance", ["money", "bills"]),
    ("work", "Work", ["job"]),
    ("personal", "Personal", ["personal admin", "admin"]),
    ("server", "Server", ["homelab", "proxmox"]),
]


def main() -> None:
    init_db()
    with connect() as conn:
        for name, display, aliases in STARTER_AREAS:
            row = create_area(conn, name, display_name=display, aliases=aliases,
                              created_by="seed")
            print(f"  area ready: {row['name']} ({row['display_name']})")
    print("Seed complete.")


if __name__ == "__main__":
    main()
