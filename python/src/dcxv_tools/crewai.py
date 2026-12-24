"""CrewAI adapter: pip install "dcxv-tools[crewai]"."""
from typing import Any

from crewai.tools import BaseTool
from pydantic import PrivateAttr

from ._schema import args_model, call
from .tools import get_tools as _core


class DcxvCrewTool(BaseTool):
    _tool: Any = PrivateAttr()

    def __init__(self, tool):
        super().__init__(name=tool.name, description=tool.description, args_schema=args_model(tool))
        self._tool = tool

    def _run(self, **kwargs):
        return call(self._tool, kwargs)


def get_tools(**kwargs):
    """Same options as dcxv_tools.get_tools (api_key, base_url, allow_write, allow_billing)."""
    return [DcxvCrewTool(t) for t in _core(**kwargs)]
