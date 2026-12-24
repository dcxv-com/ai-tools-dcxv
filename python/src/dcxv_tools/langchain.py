"""LangChain adapter: pip install "dcxv-tools[langchain]"."""
from langchain_core.tools import StructuredTool, ToolException

from ._schema import args_model, call
from .client import DcxvError
from .tools import get_tools as _core


def _run(tool, kw):
    try:
        return call(tool, kw)
    except DcxvError as e:
        raise ToolException(str(e)) from None


def to_langchain(tool):
    # handle_tool_error: a refusal goes back to the model as the tool's answer, as in the AI SDK
    return StructuredTool.from_function(func=lambda **kw: _run(tool, kw), name=tool.name, description=tool.description,
                                        args_schema=args_model(tool), handle_tool_error=True)


def get_tools(**kwargs):
    """Same options as dcxv_tools.get_tools (api_key, base_url, allow_write, allow_billing)."""
    return [to_langchain(t) for t in _core(**kwargs)]
