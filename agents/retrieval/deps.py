"""Shared setup for the retrieval tools: domain settings, HTTP cache, known papers and inbox.

The tools in core/ are deterministic Python; tool.py exposes them to screening as a
JSON command line (prepare, acquire, PDF submission). No model is used here.
"""
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from threading import RLock

from core.http import Http
from core.kb import KnownPapers

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
sys.path.insert(0, str(REPO))
from agents.common import runtime
from KB.opkc import store


@dataclass
class Domain:
    name: str
    description: str
    relevance: str
    seed_queries: list
    kb_index: str = ""
    status_index: str = ""
    max_papers: int = 5
    max_model_requests: int = 40
    min_searches: int = 0
    max_datasets: int = field(default_factory=lambda: runtime.load()['retrieval']['max_datasets'])
    max_dataset_bytes: int = field(default_factory=lambda: runtime.load()['retrieval']['max_dataset_bytes'])
    max_total_dataset_bytes: int = field(default_factory=lambda: runtime.load()['retrieval']['max_total_dataset_bytes'])
    max_data_sources: int = field(default_factory=lambda: runtime.load()['retrieval']['max_data_sources'])
    max_data_candidates: int = field(default_factory=lambda: runtime.load()['retrieval']['max_data_candidates'])

    @classmethod
    def load(cls, path):
        data = tomllib.loads(Path(path).read_text())
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class Deps:
    """Everything the tools share during one run."""
    domain: Domain
    http: Http
    known: KnownPapers
    inbox: Path
    gold_labels: dict = field(default_factory=dict)  # doi -> label, when evaluating against OPKC
    delivered: list = field(default_factory=list)
    trace: list = field(default_factory=list)        # every tool call: name, args, seconds, summary
    verbose: bool = False                            # print each tool call as it happens
    seen: set = field(default_factory=set)           # every DOI shown to the model (for evaluation)
    single_paper: bool = False                       # a run about one given DOI: no survey needed
    with_data: bool = False
    data_sources: dict = field(default_factory=dict)
    data_candidates: dict = field(default_factory=dict)
    model_attempts: int = 0
    model_messages: list = field(default_factory=list)
    delivery_lock: object = field(default_factory=RLock)
    delivered_records: list = field(default_factory=list)
    abstract_reads: set = field(default_factory=set)
    records: dict = field(default_factory=dict)      # doi -> search record, reused by read_abstracts


def make_deps(domain_path, inbox, cache_dir=None, offline=False, gold_labels=None,
              kb_index=None, verbose=False):
    config = runtime.load()
    domain = Domain.load(domain_path)
    for name,value in config['retrieval'].items():
        setattr(domain,name,value)
    base = Path(domain_path).resolve().parent.parent  # paths in the TOML are relative to retrieval/
    kb = kb_index or (base / domain.kb_index if domain.kb_index else None)
    if kb is not None and Path(kb).resolve() == store.INDEX_PATH:
        store.ensure_fresh()
    status = base / domain.status_index if domain.status_index else None
    inbox = Path(inbox)
    inbox.mkdir(parents=True, exist_ok=True)
    return Deps(domain=domain, http=Http(cache_dir or ROOT / ".cache/http", offline=offline),
                known=KnownPapers(kb, status, inbox), inbox=inbox,
                gold_labels=gold_labels or {}, verbose=verbose)
