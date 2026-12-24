"""Tool params -> a pydantic model (every supported framework depends on pydantic; the core does not)."""
from typing import Literal

from pydantic import ConfigDict, Field, create_model


def args_model(tool):
    fields = {}
    for p in tool.params:
        t = Literal[p.choices] if p.choices else p.type
        kw = {'description': p.description}
        if p.min is not None:
            kw['ge'] = p.min
        if p.max is not None:
            kw['le'] = p.max
        if p.pattern:
            kw['pattern'] = p.pattern
        if p.max_len:
            kw['max_length'] = p.max_len
        if p.required:
            fields[p.name] = (t, Field(..., **kw))
        else:
            fields[p.name] = (t | None, Field(p.default, **kw))
    # strict: no '7' -> 7 or True -> 1 before the core sees it
    return create_model(''.join(w.title() for w in tool.name.split('_')) + 'Args', __config__=ConfigDict(strict=True), **fields)


def call(tool, kwargs):
    # frameworks pass every declared field (None for the omitted ones): drop those so the core applies its defaults
    return tool(**{k: v for k, v in kwargs.items() if v is not None})
