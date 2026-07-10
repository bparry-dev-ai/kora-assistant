"""Test setup: point Kora at a throwaway data dir and force MOCK mode BEFORE the app
imports its config singleton.
"""
import os
import tempfile

os.environ.setdefault("KORA_LLM_MODE", "mock")
os.environ.setdefault("KORA_TOKEN", "test-token")
os.environ["KORA_DATA_DIR"] = tempfile.mkdtemp(prefix="kora_test_")
