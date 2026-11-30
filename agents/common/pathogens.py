"""Pathogen reference (KB/opkc/pathogens.json): background biology shared by screening and action.

Used as CONTEXT for models (reservoir, vectors, transmission, typical hosts and specimens) and by code
rules (an RNA genome makes 'qPCR' an RT-qPCR; listed vectors make pooled vector surveillance relevant;
an unexpected host is flagged for the curator). It is never evidence for a paper's own values.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[2] / 'KB/opkc/pathogens.json'


@lru_cache(maxsize=4)
def _load(path, mtime):
    data = json.loads(Path(path).read_text())
    return {k: v for k, v in (data.get('pathogens') or {}).items() if not k.startswith('_')}


def reference(path=None):
    """{canonical pathogen: entry}."""
    path = Path(path or DEFAULT_PATH)
    if not path.exists():
        return {}
    return _load(str(path.resolve()), path.stat().st_mtime_ns)


def _norm(text, fold=True):
    text = re.sub(r'[\s\-\u2010\u2011\u2012\u2013\u2014\u2212_]+', ' ', str(text or '')).strip()
    return text.casefold() if fold else text


def entry(name):
    """(canonical name, entry) for a pathogen name or alias, or (None, None)."""
    wanted = _norm(name)
    if not wanted:
        return None, None
    for canonical, item in reference().items():
        if wanted in {_norm(canonical), *(_norm(a) for a in item.get('aliases') or [])}:
            return canonical, item
    return None, None


def mentioned(text):
    """Canonical reference pathogens whose name or an alias appears as a whole term in `text`,
    in reference order. Used to scope prompt background to the pathogens a paper is about."""
    # Short aliases (RSV, HIV, MeV, IAV) match case-sensitively so 'MeV' as a unit or 'hiv' inside
    # other wording is not read as a pathogen; longer names match case-insensitively.
    folded, exact = f" {_norm(text)} ", f" {_norm(text, fold=False)} "
    found = []
    for canonical, item in reference().items():
        for term in (canonical, *(item.get('aliases') or [])):
            short = len(_norm(term)) <= 4
            term, haystack = (_norm(term, fold=False), exact) if short else (_norm(term), folded)
            if term and re.search(r'(?<![0-9A-Za-z])' + re.escape(term) + r'(?![0-9A-Za-z])', haystack):
                found.append(canonical)
                break
    return found


def vocabulary_aliases():
    """{canonical: [aliases]} for the Pathogen vocabulary."""
    return {canonical: list(item.get('aliases') or []) for canonical, item in reference().items()}


def genome(name):
    return (entry(name)[1] or {}).get('genome')


def has_vectors(name):
    return bool((entry(name)[1] or {}).get('vectors'))


def host_warning(pathogen, species):
    """A curator warning when a host species is not among the pathogen's listed hosts (never an error:
    a new host, e.g. H5N1 in cattle, is exactly what a paper may report)."""
    canonical, item = entry(pathogen)
    if not item or not species:
        return None
    hosts = {_norm(h) for h in (item.get('hosts') or []) + (item.get('incidental_hosts') or [])}
    if _norm(species) in hosts or _norm(species).rstrip('s') in {h.rstrip('s') for h in hosts}:
        return None
    return (f"host {species!r} is not among the reference hosts of {canonical} "
            f"({', '.join(item.get('hosts') or [])}); confirm it is the measured host")


def context(names=None, limit=900):
    """Short background lines for model prompts: all reference pathogens, or the named ones."""
    lines = []
    chosen = reference().items() if not names else [entry(n) for n in names if entry(n)[0]]
    for canonical, item in chosen:
        if not item:
            continue
        # pathogen_type is virus/bacterium/parasite; an entry without one is not assumed to be a virus.
        # The genome is shown for viruses (RNA vs DNA matters there); cellular pathogens are all DNA.
        kind = item.get('pathogen_type') or 'pathogen'
        genome = f"{item.get('genome')} " if kind in ('virus', 'pathogen') and item.get('genome') else ''
        parts = [f"{genome}{kind} ({item.get('family')})",
                 'reservoir: ' + ', '.join(item.get('reservoir') or []) if item.get('reservoir') else '',
                 'vectors: ' + ', '.join(item.get('vectors')) if item.get('vectors') else 'no vector',
                 'transmission: ' + ', '.join(item.get('transmission') or []),
                 f"{item.get('subtype_label')}: " + ', '.join((item.get('subtypes') or [])[:6]) if item.get('subtype_label') else '']
        lines.append(f"- {canonical}: " + '; '.join(p for p in parts if p))
    text = 'PATHOGEN BACKGROUND (context only; never evidence for this paper\'s values)\n' + '\n'.join(lines)
    return text[:limit * max(1, len(lines))] if lines else ''
