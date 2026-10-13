"""The Retrieval agent: find papers worth screening and deliver screener-ready markdown.

The agent is a Pydantic AI agent with a goal and seven tools. The model decides
what to search, which candidates are in scope, whether a preprint and a journal
paper are the same study, and when to retry or stop. The tools are plain,
deterministic Python (core/): they call public literature APIs, convert and
validate full text, and write files. The model never writes files directly
and never edits the KB.

    goal ──► kb_overview ──► search_literature / citation_neighbors ──► one line per new candidate
                        │ model: skim titles, read_abstracts, in scope? a preprint?
                        ▼
             find_other_versions ──► model: same study? which version to fetch?
                        ▼
             retrieve_paper ──► convert + validate ──► inbox/<paper_id>/paper.md + meta.json
                        │ model: failed? try another route, or skip
                        ▼
             RetrievalReport (delivered, skipped with reasons, version links, curator questions)
"""
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent, RunContext

from core import retrieve as retrieval
from core import sources
from core.http import Http
from core.kb import KnownPapers, title_similarity

ROOT = Path(__file__).resolve().parent


# ------------------------------------------------------------------ configuration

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
    records: dict = field(default_factory=dict)      # doi -> search record, reused by read_abstracts


# ------------------------------------------------------------------ output

class Delivered(BaseModel):
    doi: str
    paper_id: str
    why_in_scope: str = Field(description="one sentence, from the title/abstract")


class Skipped(BaseModel):
    doi: str
    reason: Literal["already_known", "version_of_known", "out_of_scope",
                    "no_usable_full_text", "budget_reached"]
    detail: str = ""


class VersionLink(BaseModel):
    preprint_doi: str
    published_doi: str
    evidence: str = Field(description="title similarity, shared authors, same cohort...")


class RetrievalReport(BaseModel):
    summary: str = Field(description="two or three sentences on what was searched and found")
    queries_used: list[str] = []
    delivered: list[Delivered] = []
    skipped: list[Skipped] = []
    version_links: list[VersionLink] = []
    questions_for_curator: list[str] = Field(
        default=[], description="uncertain calls a person should make, one question each")


# ------------------------------------------------------------------ agent

INSTRUCTIONS = """You are the Retrieval agent of LivingKB for {name}: {description}

Your job: find papers worth screening, fetch their full text, and deliver screener-ready
markdown. You do not decide whether a paper enters the KB; the Screening agent and a
human curator do. Within scope, lean toward recall.

What is in scope:
{relevance}
Suggested starting searches (Europe PMC syntax; refine them as you learn):
{queries}

How to work:
- Start with kb_overview to see what the KB already covers (pathogens, hosts, recent papers).
- Survey before you deliver (retrieve_paper refuses until you have run {min_searches} searches or
  citation chases). Use different searches that together cover the in-scope pathogens and host
  species, not only the most common one, with max_results around 40; chase citations of two or
  three recent KB papers with citation_neighbors. Refine queries that return off-topic or known
  papers.
- Then rank the new in-scope candidates and spend the delivery budget on the most promising,
  preferring variety across pathogens and study types.
- Search results are one line per new candidate (papers already in the KB are hidden and
  counted). Skim the titles, then read_abstracts for the promising ones before deciding.
- Skip papers that are clearly out of scope from their title/abstract (out_of_scope, one-line
  detail; list only papers you considered). When unsure, retrieve: the screener decides.
- For a preprint, call find_other_versions. If a journal version exists, retrieve the journal
  version and record a version link; if that journal version is already known, skip the
  preprint as version_of_known. Link versions only when the evidence supports it (title
  similarity, shared authors, same cohort); if unsure, add a question for the curator.
- retrieve_paper fetches, converts and checks one paper. If it fails, look at the attempts:
  retry with another available route if there is one, otherwise skip (no_usable_full_text).
- Deliver at most {max_papers} papers. Stop when you reach that or run out of promising
  candidates, then return the report.
"""

# Guard rail for smaller models: when a tool call or the final report is malformed, the model
# sees the validation error and tries again (Pydantic AI's default is a single retry).
agent = Agent(deps_type=Deps, output_type=RetrievalReport, name="retrieval",
              retries={"tools": 2, "output": 3})


@agent.instructions
def _instructions(ctx: RunContext[Deps]) -> str:
    d = ctx.deps.domain
    return INSTRUCTIONS.format(name=d.name, description=d.description.strip(),
                               relevance=d.relevance.strip(),
                               queries="\n".join(f"  {q}" for q in d.seed_queries),
                               max_papers=d.max_papers, min_searches=d.min_searches)


def _traced(ctx, name, args, fn):
    t0 = time.time()
    result = fn()
    step = {"tool": name, "args": args, "seconds": round(time.time() - t0, 2),
            "result": _summary(result)}
    ctx.deps.trace.append(step)
    if ctx.deps.verbose:
        print(f"  [{len(ctx.deps.trace):>2}] {name}({args}) -> {step['result']}", flush=True)
    return result


def _summary(result):
    if isinstance(result, list):
        return f"{len(result)} items"
    if isinstance(result, dict):
        return {k: result[k] for k in ("doi", "delivered", "route", "reason") if k in result}
    return str(result)[:200]


def _skim(ctx, records, total=None):
    """The compact view of search hits the model skims: one line per new paper.

    Known papers are counted, not listed. Abstracts are fetched separately with read_abstracts,
    so the model can skim many titles without carrying every abstract through the conversation.
    """
    lines, known = [], 0
    for rec in records:
        doi = rec.get("doi")
        if not doi:
            continue
        ctx.deps.seen.add(doi)
        ctx.deps.records.setdefault(doi, rec)
        if ctx.deps.known.lookup(doi):
            known += 1
            continue
        kind = "preprint" if rec.get("is_preprint") else (rec.get("journal") or "journal")[:30]
        lines.append(f"{doi} | {(rec.get('date') or '')[:7]} | {kind} | {(rec.get('title') or '')[:150]}")
    out = {"new_candidates": lines, "already_known_hidden": known}
    if total is not None:
        out["total_hits"] = total
    return out


@agent.tool
def kb_overview(ctx: RunContext[Deps]) -> dict:
    """What the KB already holds: counts by status, pathogen and host tag, and the most recent
    papers (good seeds for citation_neighbors). Use it to plan searches that cover the KB's scope."""
    return _traced(ctx, "kb_overview", {}, ctx.deps.known.overview)


@agent.tool
def search_literature(ctx: RunContext[Deps], query: str, max_results: int = 40) -> dict:
    """Search Europe PMC (journal articles and bioRxiv/medRxiv preprints); skim the titles.

    `query` uses Europe PMC syntax, e.g. '"viral load" AND kinetics AND PUB_YEAR:[2023 TO 2026]'.
    Returns total_hits, one line per new candidate ('doi | year-month | journal or preprint |
    title'; at most 60) and how many already-known papers were hidden. Use read_abstracts on the
    titles worth a closer look.
    """
    max_results = max(1, min(int(max_results), 60))

    def run():
        total, records = sources.epmc_search_with_count(ctx.deps.http, query, max_results)
        return _skim(ctx, records, total)
    return _traced(ctx, "search_literature", {"query": query, "max_results": max_results}, run)


@agent.tool
def citation_neighbors(ctx: RunContext[Deps], doi: str,
                       direction: Literal["citing", "references"] = "citing",
                       max_results: int = 40) -> dict:
    """Papers that cite `doi` (direction='citing') or that `doi` cites ('references'), via OpenAlex,
    in the same one-line format as search_literature. New studies of the same kind often cite a
    KB paper, so recent KB papers make good seeds."""
    fn = sources.openalex_citing if direction == "citing" else sources.openalex_references
    max_results = max(1, min(int(max_results), 60))
    return _traced(ctx, "citation_neighbors", {"doi": doi, "direction": direction},
                   lambda: _skim(ctx, fn(ctx.deps.http, doi, max_results)))


@agent.tool
def read_abstracts(ctx: RunContext[Deps], dois: list[str]) -> list[dict]:
    """Abstracts (and full-text availability) for up to 10 candidates, to judge scope."""
    def run():
        out = []
        for doi in dois[:10]:
            doi = sources.normalize_doi(doi)
            rec = ctx.deps.records.get(doi) or sources.epmc_by_doi(ctx.deps.http, doi) or {}
            out.append({"doi": doi, "title": rec.get("title"), "journal": rec.get("journal"),
                        "is_preprint": rec.get("is_preprint"),
                        "open_full_text": bool(rec.get("pmcid") or rec.get("pdf_urls")
                                               or sources.is_rxiv(doi)),
                        "abstract": (rec.get("abstract") or "(no abstract in Europe PMC)")[:900]})
        return out
    return _traced(ctx, "read_abstracts", {"dois": dois[:10]}, run)


@agent.tool
def check_known(ctx: RunContext[Deps], doi: str, title: str = "") -> dict:
    """Is this DOI already in the KB, screening's index or our inbox? Also lists KB entries
    with a similar title (a published version under a different DOI)."""
    def run():
        return {"doi": sources.normalize_doi(doi), "known": ctx.deps.known.lookup(doi),
                "similar_titles_in_kb": ctx.deps.known.similar_titles(title) if title else []}
    return _traced(ctx, "check_known", {"doi": doi}, run)


@agent.tool
def find_other_versions(ctx: RunContext[Deps], doi: str) -> dict:
    """Other versions of a paper: posted preprint versions, and journal articles with a similar
    title. Each candidate has title_similarity (0-1) and shared_authors, computed by code;
    you decide whether it is the same study."""
    def run():
        http = ctx.deps.http
        rec = sources.epmc_by_doi(http, doi) or {}
        oa, _ = sources.openalex_work(http, doi)
        title = rec.get("title") or (oa or {}).get("title") or ""
        authors = rec.get("authors") or []
        if len(authors) < 3 and oa:  # Europe PMC sometimes lists only a consortium name
            authors = oa.get("authors") or authors
        authors = {a.lower() for a in authors}
        versions = sources.preprint_versions(http, doi)
        words = " ".join(w for w in title.split() if len(w) > 3)[:200]
        hits = sources.epmc_search(http, f'TITLE:({words}) NOT SRC:PPR', 8) if words else []
        if not hits and authors:
            first = sorted(authors)[0]
            hits = sources.epmc_search(http, f'AUTH:"{first}" NOT SRC:PPR', 8)
        candidates = []
        for h in hits:
            if not h.get("doi") or h["doi"] == sources.normalize_doi(doi):
                continue
            sim = title_similarity(title, h["title"])
            h_authors = h.get("authors", [])
            if len(h_authors) < 3 and sim >= 0.3:
                h_oa, _ = sources.openalex_work(http, h["doi"])
                h_authors = (h_oa or {}).get("authors") or h_authors
            shared = sorted(authors & {a.lower() for a in h_authors})
            if sim >= 0.2 or len(shared) >= 2:
                known = ctx.deps.known.lookup(h["doi"])
                candidates.append({"doi": h["doi"], "title": h["title"], "journal": h["journal"],
                                   "date": h["date"], "title_similarity": sim,
                                   "shared_authors": shared[:8], "n_authors": len(h_authors),
                                   "known": known and f"{known['where']}: {known['study_id']}"})
        return {"doi": sources.normalize_doi(doi), "title": title, "n_authors": len(authors),
                "preprint_versions": [{k: v[k] for k in ("version", "date", "published_doi")}
                                      for v in versions],
                "recorded_published_doi": next((v["published_doi"] for v in reversed(versions)
                                                if v["published_doi"]), None),
                "journal_candidates": sorted(candidates, key=lambda c: -c["title_similarity"])[:5]}
    return _traced(ctx, "find_other_versions", {"doi": doi}, run)


@agent.tool(sequential=True)  # writes files and spends the delivery budget: one at a time
def retrieve_paper(ctx: RunContext[Deps], doi: str,
                   route: Literal["auto", "jats_pmc", "jats_preprint", "pdf"] = "auto",
                   related_versions: list[str] = []) -> dict:
    """Fetch, convert and validate one paper; deliver it to the screener if it passes.

    route='auto' tries structured XML first, then PDF. `related_versions` lists other DOIs of
    the same study (e.g. its preprint) so the screener sees the link.
    Returns delivered (bool), the route used, warnings, and every attempt with its issues.
    """
    if len(ctx.deps.delivered) >= ctx.deps.domain.max_papers:
        return {"doi": doi, "delivered": False,
                "reason": f"budget reached: {ctx.deps.domain.max_papers} papers already delivered"}
    known = ctx.deps.known.lookup(doi)
    if known:
        return {"doi": doi, "delivered": False, "reason": f"already known ({known['where']})"}
    searches = sum(s["tool"] in ("search_literature", "citation_neighbors") for s in ctx.deps.trace)
    if searches < ctx.deps.domain.min_searches and not ctx.deps.single_paper:
        return {"doi": doi, "delivered": False,
                "reason": f"survey first: {searches} of {ctx.deps.domain.min_searches} searches or "
                          f"citation chases done; keep exploring before retrieving"}

    def run():
        report = retrieval.retrieve(ctx.deps, doi, route, related_versions)
        if report["delivered"]:
            ctx.deps.delivered.append(report["paper_id"])
        return report
    return _traced(ctx, "retrieve_paper", {"doi": doi, "route": route}, run)


def make_deps(domain_path, inbox, cache_dir=None, offline=False, gold_labels=None,
              kb_index=None, verbose=False):
    domain = Domain.load(domain_path)
    base = Path(domain_path).resolve().parent.parent  # paths in the TOML are relative to retrieval/
    kb = kb_index or (base / domain.kb_index if domain.kb_index else None)
    status = base / domain.status_index if domain.status_index else None
    inbox = Path(inbox)
    inbox.mkdir(parents=True, exist_ok=True)
    return Deps(domain=domain, http=Http(cache_dir or ROOT / ".cache/http", offline=offline),
                known=KnownPapers(kb, status, inbox), inbox=inbox,
                gold_labels=gold_labels or {}, verbose=verbose)
