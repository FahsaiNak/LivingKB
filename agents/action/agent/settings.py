"""Paths and knobs, read from the environment at call time (so tests and the demo can redirect them).

  OPKC_KB_PATH             the KB CSV                 (default KB/opkc/opkc.csv)
  OPKC_SCHEMA_PATH         the OPKC schema JSON       (default KB/opkc/schema.json)
  OPKC_CORPUS_DIR          screening/retrieval reference JSON+CSV (kb_index.csv,
                           opkc_papers.csv, data_manifest.json, corpus.json;
                           default: KB/opkc for the central target only)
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

KB/schema defaults resolve from the source files. Relative explicit overrides
and proposal/checkpoint defaults resolve against the working directory.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from agents.common import runtime
from KB.opkc import store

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
    return Path(os.environ.get("OPKC_KB_PATH", store.KB_PATH))


DEFAULT_SCHEMA_PATH = store.SCHEMA_PATH


def schema_path() -> Path:
    return Path(os.environ.get("OPKC_SCHEMA_PATH", DEFAULT_SCHEMA_PATH))


def corpus_dir():
    """Use the current target's derived index; custom targets need an explicit index."""
    env = os.environ.get("OPKC_CORPUS_DIR")
    if env:
        path = Path(env)
        return path if path.is_dir() else None
    if kb_path().resolve() == store.KB_PATH:
        store.ensure_fresh()
        return store.ROOT
    return None


# >>> NEW: provider / model / key / url, per role ("main" = agent + proposer, "verifier")
def provider(role="main") -> str:
    config = runtime.load()['action']
    if role=='verifier':
        p = os.environ.get('KB_VERIFIER_PROVIDER') or config['verifier_provider'] or provider('main')
    else:
        p = os.environ.get('KB_PROVIDER') or config['provider']
    p = p.strip().lower()
    if p not in PROVIDERS:
        raise ValueError(f"Unknown provider {p!r}. Use one of: {', '.join(PROVIDERS)}.")
    return p


def _same_as_main(role) -> bool:
    return role in ("main", "mapper") or provider("verifier") == provider("main")


# >>> CHANGED: was `os.environ.get("KB_MODEL", "qwen3:4b")`; default now depends on the provider
def model_name(role="main") -> str:
    config = runtime.load()['action']
    if role=='verifier':
        if os.environ.get('KB_VERIFIER_MODEL'):
            return os.environ['KB_VERIFIER_MODEL']
        if config['verifier_model'] and provider(role)==(config['verifier_provider'] or config['provider']):
            return config['verifier_model']
        if _same_as_main(role):
            return model_name('main')
    elif role == 'mapper':
        # The Mapper's own model; default qwen3:14b like the planner, so no model reload between them.
        return os.environ.get('KB_MAPPER_MODEL') or config.get('mapper_model') or model_name('main')
    elif os.environ.get('KB_MODEL'):
        return os.environ['KB_MODEL']
    return config['model'] if provider(role)==config['provider'] else DEFAULT_MODELS[provider(role)]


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
    config = runtime.load()['action']
    if role=='verifier':
        if os.environ.get('KB_VERIFIER_BASE_URL'):
            return os.environ['KB_VERIFIER_BASE_URL']
        if config['verifier_base_url']:
            return config['verifier_base_url']
        return base_url('main') if _same_as_main(role) else None
    if os.environ.get('KB_BASE_URL'):
        return os.environ['KB_BASE_URL']
    if provider(role)=='ollama':
        return os.environ.get('OLLAMA_HOST') or config['base_url'] or runtime.ollama_host()
    return config['base_url']


def num_ctx() -> int:
    return int(os.environ.get("KB_NUM_CTX", runtime.load()["action"]["num_ctx"]))


def paper_excerpt_chars(default: int = 8000) -> int:
    """Character budget for the bounded paper excerpt shown to the proposer and verifier. A larger
    budget lets them read more of the paper (find the right quote, time anchor and cohort sentence),
    at the cost of more input tokens. Scales with the context window so a bigger num_ctx actually
    pulls in more source text; capped so it never dominates the window. Override with
    KB_PAPER_EXCERPT_CHARS or config action.paper_excerpt_chars."""
    env = os.environ.get("KB_PAPER_EXCERPT_CHARS")
    if env is not None:
        try:
            return max(1000, int(env))
        except ValueError:
            pass
    configured = runtime.load()["action"].get("paper_excerpt_chars")
    if configured:
        return max(1000, int(configured))
    # ~3.5 chars/token; use up to half the context window for the paper excerpt, floored at `default`.
    return max(default, int(num_ctx() * 3.5 * 0.5))


def max_rows_per_target() -> int:
    return int(os.environ.get("KB_MAX_ROWS_PER_TARGET", runtime.load()["action"]["max_rows_per_target"]))


def num_predict() -> int:
    return int(os.environ.get("KB_NUM_PREDICT", runtime.load()["action"]["num_predict"]))


def reasoning():
    """False switches a model's 'thinking' off (long hidden reasoning is slow and heavy);
    None leaves the model's own default. Ollama only."""
    return None if os.environ.get("KB_REASONING", runtime.load()["action"]["reasoning"]).lower() in ("default", "on", "auto") else False


def auto_recruit() -> bool:
    """Whether a verified recruit of a NOT-yet-represented paper may be applied without the
    human approval pause. Off by default (every KB write still needs a person). Set via
    config action.auto_recruit or the KB_AUTO_RECRUIT environment variable (1/true/on)."""
    env = os.environ.get("KB_AUTO_RECRUIT")
    if env is not None:
        return env.strip().lower() in ("1", "true", "on", "yes")
    return bool(runtime.load()["action"].get("auto_recruit", False))


def _flag(env_name: str, config_key: str, default: bool = False) -> bool:
    env = os.environ.get(env_name)
    if env is not None:
        return env.strip().lower() in ("1", "true", "on", "yes")
    return bool(runtime.load()["action"].get(config_key, default))


def lenient_extraction() -> bool:
    """Demote a named set of policy-level extraction blocks (output-unit representation vs. raw
    units, cross-publication cohort lineage, pooled-source readiness) from hard errors to
    reviewer warnings, so a scientifically sound extraction still reaches approval. The genuine
    data-integrity checks (wrong column bindings, contradicted constants, duplicate identities,
    Ct>100, non-detect-at-LOD) still block. Set via config action.lenient_extraction or the
    KB_LENIENT_EXTRACTION environment variable (1/true/on)."""
    return _flag("KB_LENIENT_EXTRACTION", "lenient_extraction")


def accept_unactionable() -> bool:
    """Route a paper that cannot produce an insertable change for a benign reason (figure data
    needs digitization, or every source row is indeterminate/non-numeric) to human review as a
    no-op acceptance instead of a failure, so auto-approve accepts it without a KB write. Set via
    config action.accept_unactionable or the KB_ACCEPT_UNACTIONABLE environment variable."""
    return _flag("KB_ACCEPT_UNACTIONABLE", "accept_unactionable")


def effective_config():
    """Serializable run settings; credential values are deliberately excluded."""
    config = runtime.load()['action']
    return {**config, 'provider':provider(), 'model':model_name(),
            'verifier_provider':provider('verifier'), 'verifier_model':model_name('verifier'),
            'base_url':base_url(), 'verifier_base_url':base_url('verifier'),
            'num_ctx':num_ctx(), 'num_predict':num_predict(),
            'max_rows_per_target':max_rows_per_target(),
            'reasoning':os.environ.get('KB_REASONING',config['reasoning']),
            'auto_recruit':auto_recruit(),
            'lenient_extraction':lenient_extraction(),
            'accept_unactionable':accept_unactionable()}
