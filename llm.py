"""LangChain-backed chat helpers.

The app used to call the raw OpenAI SDK (``client.chat.completions.create``).
It now goes through ``langchain-openai``'s :class:`ChatOpenAI` runnables composed
with LangChain output parsers, so every feature is a small LCEL chain:

    messages → ChatOpenAI → (StrOutputParser | JsonOutputParser)

The app's **live key reload** still holds: a fresh ``ChatOpenAI`` is built per call
from the current ``OPENAI_API_KEY``, so a key set in the Config tab (or pulled from
Drive) takes effect without restarting. Key management itself stays in
``openai_client`` (``reload`` / ``key_ok`` / ``set_key`` / ``supports_temperature``).

Two helpers mirror the two response shapes the routes need:

* :func:`chat_text` — returns the model's text (StrOutputParser).
* :func:`chat_json` — JSON-mode call, returns a parsed ``dict`` (JsonOutputParser).

Both accept either a *role* (mapped to a model via ``model_config``) or a literal
model name, and an optional ``temperature`` (dropped automatically for models that
reject it — both here and, redundantly, inside ``langchain-openai`` for GPT-5/o-series).
"""
import os

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.output_parsers import JsonOutputParser, StrOutputParser
from langchain_openai import ChatOpenAI

import model_config
from openai_client import supports_temperature

_JSON_FORMAT = {"type": "json_object"}
# A non-empty placeholder so ChatOpenAI can be constructed with no key configured;
# the actual request then raises openai.AuthenticationError, which api.main turns
# into a 503 {"need_key": true} redirect to the Config tab (the "runs without a
# key" contract). Constructing with an empty string would raise a non-OpenAI error.
_NO_KEY = "sk-no-key-configured"


def _resolve_model(role_or_model: str) -> str:
    """Map a known role to its configured model; pass any other string through."""
    if role_or_model in model_config.DEFAULTS:
        return model_config.get(role_or_model)
    return role_or_model


def _build(model_name: str, *, temperature=None, json_mode=False) -> ChatOpenAI:
    kwargs = {
        "model": model_name,
        "api_key": os.environ.get("OPENAI_API_KEY") or _NO_KEY,
    }
    if temperature is not None and supports_temperature(model_name):
        kwargs["temperature"] = temperature
    llm = ChatOpenAI(**kwargs)
    if json_mode:
        llm = llm.bind(response_format=_JSON_FORMAT)
    return llm


def _to_messages(system, user, messages):
    """Build LangChain message objects from either (system, user) or a raw list."""
    if messages is not None:
        role_cls = {"system": SystemMessage, "assistant": AIMessage}
        return [role_cls.get(m["role"], HumanMessage)(content=m["content"]) for m in messages]
    out = []
    if system:
        out.append(SystemMessage(content=system))
    out.append(HumanMessage(content=user))
    return out


def chat_text(role_or_model: str, *, system=None, user=None, messages=None, temperature=None) -> str:
    """Invoke a chat model and return its text content (LCEL: model | StrOutputParser)."""
    model = _build(_resolve_model(role_or_model), temperature=temperature)
    chain = model | StrOutputParser()
    return chain.invoke(_to_messages(system, user, messages))


def chat_json(role_or_model: str, *, system=None, user=None, messages=None, temperature=None) -> dict:
    """Invoke a chat model in JSON mode and return the parsed object (model | JsonOutputParser)."""
    model = _build(_resolve_model(role_or_model), temperature=temperature, json_mode=True)
    chain = model | JsonOutputParser()
    return chain.invoke(_to_messages(system, user, messages))
