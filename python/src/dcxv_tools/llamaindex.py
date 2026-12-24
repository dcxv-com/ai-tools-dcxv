"""LlamaIndex adapter: pip install "dcxv-tools[llamaindex]"."""
from llama_index.core.tools import FunctionTool

from ._schema import args_model, call
from .tools import get_tools as _core


def to_llamaindex(tool):
    return FunctionTool.from_defaults(fn=lambda **kw: call(tool, kw), name=tool.name, description=tool.description, fn_schema=args_model(tool))


def get_tools(**kwargs):
    """Same options as dcxv_tools.get_tools (api_key, base_url, allow_write, allow_billing)."""
    return [to_llamaindex(t) for t in _core(**kwargs)]
