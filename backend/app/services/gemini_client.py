import importlib
import sys

sys.modules[__name__] = importlib.import_module("app.ai.clients.gemini_client")
