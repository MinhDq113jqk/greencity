import importlib
import sys

sys.modules[__name__] = importlib.import_module("app.ai.clients.llm_client")
