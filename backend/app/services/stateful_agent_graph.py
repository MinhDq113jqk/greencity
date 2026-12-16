import importlib
import sys

sys.modules[__name__] = importlib.import_module("app.ai.agents.action_graph")
