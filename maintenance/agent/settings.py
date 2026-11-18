"""Paths and knobs, read from the environment at call time (so tests and the demo can redirect them).

  OPKC_KB_PATH             the KB CSV                 (default data/kb/opkc.csv)
  OPKC_SCHEMA_PATH         the OPKC schema JSON       (default schemas/opkc_schema.json)
  OPKC_CORPUS_DIR          screening/retrieval reference JSON+CSV (kb_index.csv,
                           opkc_papers.csv, data_manifest.json, corpus.json;
                           default: ../retrieval/fixtures/opkc)
  KB_MAX_ROWS_PER_TARGET   widest row match allowed   (default 1000)
  KB_NUM_PREDICT           cap on tokens per answer   (default 2048)
  KB_NUM_CTX               context window in tokens   (default 16384; Ollama only)
  KB_REASONING             'off' (default) stops qwen3-style thinking; 'default' leaves it on (Ollama only)

  # >>> NEW: model selection (see agent/llm.py)
  KB_PROVIDER              ollama | openai | anthropic     (default ollama)
  KB_MODEL                 model name                      (default depends on provider, see DEFAULT_MODELS)
  KB_API_KEY               API key (or use OPENAI_API_KEY / ANTHROPIC_API_KEY)
  KB_BASE_URL              custom endpoint: an OpenAI-compatible server (vLLM, LM Studio,
                           OpenRouter, Azure...) or a remote Ollama host
  KB_VERIFIER_PROVIDER     optional: use a DIFFERENT provider for the independent verifier
  KB_VERIFIER_MODEL        optional: different model for the verifier
  KB_VERIFIER_API_KEY / KB_VERIFIER_BASE_URL   optional overrides for the verifier

Relative defaults resolve against the working directory (run from maintenance/).
"""
import os
from pathlib import Path

# >>> NEW: pick up a .env file if python-dotenv is installed (keeps API keys out of the shell history)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# >>> NEW
PROVIDERS = ("ollama", "openai", "anthropic")
DEFAULT_MODELS = {"ollama": "qwen3:4b", "openai": "gpt-4o-mini", "anthropic": "claude-sonnet-5-5"}
KEY_ENV = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}


def kb_path() -> Path:
    return Path(os.environ.get("OPKC_KB_PATH", "data/kb/opkc.csv"))


def schema_path() -> Path:
    return Path(os.environ.get("OPKC_SCHEMA_PATH", "schemas/opkc_schema.json"))


def corpus_dir():
    """Folder of retrieval/screening reference JSON/CSV (kb_index.csv, opkc_papers.csv,
    data_manifest.json, corpus.json). Default: the sibling retrieval project's fixtures.
    Returns None if it cannot be found, so corpus lookups degrade to 'unknown'."""
    env = os.environ.get("OPKC_CORPUS_DIR")
    if env:
        p = Path(env)
        return p if p.is_dir() else None
    here = Path(__file__).resolve().parents[2]   # .../LivingKB
    for cand in (here / "retrieval" / "fixtures" / "opkc",):
        if cand.is_dir():
            return cand
    return None


# >>> NEW: provider / model / key / url, per role ("main" = agent + proposer, "verifier")
def provider(role="main") -> str:
    p = os.environ.get("KB_VERIFIER_PROVIDER") if role == "verifier" else None
    p = (p or os.environ.get("KB_PROVIDER", "ollama")).strip().lower()
    if p not in PROVIDERS:
        raise ValueError(f"Unknown provider {p!r}. Use one of: {', '.join(PROVIDERS)}.")
    return p


def _same_as_main(role) -> bool:
    return role == "main" or provider("verifier") == provider("main")


# >>> CHANGED: was `os.environ.get("KB_MODEL", "qwen3:4b")`; default now depends on the provider
def model_name(role="main") -> str:
    if role == "verifier" and os.environ.get("KB_VERIFIER_MODEL"):
        return os.environ["KB_VERIFIER_MODEL"]
    if _same_as_main(role) and os.environ.get("KB_MODEL"):
        return os.environ["KB_MODEL"]
    return DEFAULT_MODELS[provider(role)]


def _file_key(p):
    # >>> NEW: fall back to agent/keys.py so no environment setup is needed
    try:
        from agent import keys
    except ImportError:
        return None
    return getattr(keys, KEY_ENV.get(p, ""), None) or None


# >>> CHANGED: order is env vars first, then agent/keys.py
def api_key(role="main"):
    if role == "verifier" and os.environ.get("KB_VERIFIER_API_KEY"):
        return os.environ["KB_VERIFIER_API_KEY"]
    p = provider(role)
    if _same_as_main(role) and os.environ.get("KB_API_KEY"):
        return os.environ["KB_API_KEY"]
    key = os.environ.get(KEY_ENV.get(p, "")) or _file_key(p)
    if key and key.startswith(("sk-PASTE", "PASTE")):
        return None                       # the untouched placeholder is not a key
    return key


def base_url(role="main"):
    if role == "verifier" and os.environ.get("KB_VERIFIER_BASE_URL"):
        return os.environ["KB_VERIFIER_BASE_URL"]
    return os.environ.get("KB_BASE_URL") if _same_as_main(role) else None


def num_ctx() -> int:
    return int(os.environ.get("KB_NUM_CTX", "16384"))


def max_rows_per_target() -> int:
    return int(os.environ.get("KB_MAX_ROWS_PER_TARGET", "1000"))


def num_predict() -> int:
    return int(os.environ.get("KB_NUM_PREDICT", "2048"))


def reasoning():
    """False switches a model's 'thinking' off (long hidden reasoning is slow and heavy);
    None leaves the model's own default. Ollama only."""
    return None if os.environ.get("KB_REASONING", "off").lower() in ("default", "on", "auto") else False
