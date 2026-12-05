"""# >>> NEW FILE: the one place that knows how to build a chat model.

Switch provider with environment variables (or run_maintenance.py --provider/--model):

    KB_PROVIDER=ollama    KB_MODEL=qwen3:4b
    KB_PROVIDER=openai    KB_MODEL=gpt-4o-mini      OPENAI_API_KEY=...
    KB_PROVIDER=anthropic KB_MODEL=claude-sonnet-5-5  ANTHROPIC_API_KEY=...

Any OpenAI-compatible server: KB_PROVIDER=openai KB_BASE_URL=http://localhost:1234/v1

Packages are imported only for the provider in use:
    pip install langchain-ollama | langchain-openai | langchain-anthropic
"""
from agent import settings
from agent.usage import TRACKER

_FIXED_TEMPERATURE = ("o1", "o3", "o4", "gpt-5")   # OpenAI reasoning models reject temperature=0


def _need(package, provider):
    return ImportError(f"Provider '{provider}' needs the '{package}' package: pip install {package}")


def make_chat_model(role="main"):
    """Return a LangChain chat model for `role` ("main" or "verifier")."""
    provider, model = settings.provider(role), settings.model_name(role)
    key, url = settings.api_key(role), settings.base_url(role)

    if provider == "ollama":
        try:
            from langchain_ollama import ChatOllama
        except ImportError:
            raise _need("langchain-ollama", provider)
        kwargs = dict(model=model, temperature=0, num_ctx=settings.num_ctx(),
                      num_predict=settings.num_predict(), reasoning=settings.reasoning(),
                      callbacks=[TRACKER])
        if model.split(':')[0] == 'gpt-oss':
            # gpt-oss cannot switch reasoning off; 'off' left its hidden reasoning unbounded and it could
            # return an empty answer. Use low effort (as screening does) and more room for the answer.
            kwargs.update(reasoning='low', num_predict=max(settings.num_predict() * 2, 4096))
        if url:
            kwargs["base_url"] = url
        return ChatOllama(**kwargs)

    if provider == "openai":
        try:
            from langchain_openai import ChatOpenAI
        except ImportError:
            raise _need("langchain-openai", provider)
        if not key and not url:
            raise RuntimeError("No OpenAI API key: set OPENAI_API_KEY (or KB_API_KEY).")
        kwargs = dict(model=model, max_tokens=settings.num_predict(), api_key=key or "not-needed",
                      callbacks=[TRACKER])
        if not model.lower().startswith(_FIXED_TEMPERATURE):
            kwargs["temperature"] = 0
        if url:
            kwargs["base_url"] = url
        return ChatOpenAI(**kwargs)

    if provider == "anthropic":
        try:
            from langchain_anthropic import ChatAnthropic
        except ImportError:
            raise _need("langchain-anthropic", provider)
        if not key:
            raise RuntimeError("No Anthropic API key: set ANTHROPIC_API_KEY (or KB_API_KEY).")
        kwargs = dict(model=model, temperature=0, max_tokens=settings.num_predict(), api_key=key,
                      callbacks=[TRACKER])
        if url:
            kwargs["base_url"] = url
        return ChatAnthropic(**kwargs)

    raise ValueError(f"Unknown provider {provider!r}")


def structured(llm, schema, role="main"):
    """llm.with_structured_output(schema), using the method each provider handles best.

    OpenAI's strict json_schema mode rejects our open-ended fields (Any, dict[str, str]),
    so OpenAI uses plain function calling instead."""
    if settings.provider(role) == "openai":
        return llm.with_structured_output(schema, method="function_calling")
    return llm.with_structured_output(schema)


def describe(role="main") -> str:
    return f"{settings.provider(role)}/{settings.model_name(role)}"
