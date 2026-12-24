"""LangChain adapter: pip install "dcxv-tools[langchain]"."""
from langchain_core.tools import StructuredTool

from ._schema import args_model, call
from .tools import get_tools as _core


def to_langchain(tool):
    return StructuredTool.from_function(func=lambda **kw: call(tool, kw), name=tool.name, description=tool.description, args_schema=args_model(tool))


def get_tools(**kwargs):
    """Same options as dcxv_tools.get_tools (api_key, base_url, allow_write, allow_billing)."""
    return [to_langchain(t) for t in _core(**kwargs)]
