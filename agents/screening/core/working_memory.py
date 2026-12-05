"""Short-term (working) memory for one paper's screening run.

Owners used to restart every recovery attempt with an empty transcript: they saw the
targeted gaps and one-line reflections but not the calls they had already made, so most
retry calls repeated earlier ones and the cycle ended as `no_new_evidence`. Everything an
owner needs is already in the graph state; this module turns it into

  * prior_calls(): the owner's earlier ReAct calls, keyed by (tool, args), so a repeat is
    answered from the stored result instead of being run again (see steps._react), and
  * summary(): a compact note for the owner's task -- calls already made, data sources
    listed but never opened, and its facts that verification already accepted.

It reads only this run's own tool log and facts: no labels, no cross-paper data.
"""
import json
import re

from .tools import valid_tool_ref

# ReAct calls made by an owner (attempt number, or d/dN for Critic defences); pipeline
# calls such as 'locator-inspect-1' or 'librarian-provenance-x-0-1' are code-driven.
# eval/scripts/trajectory_audit.py and attribute_failures.py import this pattern.
REACT_ID = re.compile(r'^(reader|locator|librarian)-(\d+|d\d*)-(\d+)$')
MAX_LISTED_CALLS = 20
MAX_LISTED_SOURCES = 8


def call_key(tool, args):
    return tool, json.dumps(args or {}, sort_keys=True)


def prior_calls(tool_log, owner):
    """{(tool, args): entry} for the owner's earlier ReAct calls; a successful call wins
    over a failed one with the same arguments."""
    prior = {}
    for entry in tool_log or []:
        m = REACT_ID.match(str(entry.get('id', '')))
        if not m or m.group(1) != owner:
            continue
        key = call_key(entry['tool'], entry.get('args'))
        if key not in prior or (not valid_tool_ref(prior[key]['id'], [prior[key]])
                                and valid_tool_ref(entry['id'], [entry])):
            prior[key] = entry
    return prior


def _brief(entry, limit=160):
    """One-line gist of a tool result."""
    result = entry.get('result')
    if isinstance(result, dict) and 'error' in result:
        text = 'ERROR: ' + str(result['error'])
    elif entry['tool'] == 'list_data_sources' and isinstance(result, dict):
        files = [s.get('file') for s in result.get('sources', []) if s.get('file')]
        text = f"{len(result.get('sources', []))} sources" + (': ' + ', '.join(files[:6]) if files else '')
    elif entry['tool'] == 'peek_table' and isinstance(result, dict) and isinstance(result.get('head'), list):
        head = result['head']
        text = (f"columns {head[0] if head else []}" + (f", sheet {result['sheet']}" if result.get('sheet') else '')
                + (f", sheets {result['sheets']}" if result.get('sheets') else ''))
    elif isinstance(result, dict):
        text = json.dumps({k: result[k] for k in list(result)[:4]})
    elif isinstance(result, list):
        text = f"{len(result)} items" + (': ' + json.dumps(result[:2]) if result else ' (empty)')
    else:
        text = str(result) if result not in (None, '') else '(empty)'
    text = ' '.join(text.split())
    return text if len(text) <= limit else text[:limit - 3] + '...'


def _opened(state):
    """(url, file) pairs and (url, file, sheet) triples already previewed or verified."""
    files, sheets = set(), set()
    for p in (state.get('inspection') or {}).get('previews', []):
        files.add((p.get('url'), p.get('file')))
        sheets.add((p.get('url'), p.get('file'), p.get('sheet')))
    for entry in state.get('tool_log') or []:
        if entry['tool'] in ('peek_table', 'verify_data_access'):
            args = entry.get('args') or {}
            files.add((args.get('url'), args.get('file')))
            sheets.add((args.get('url'), args.get('file'), args.get('sheet') or None))
    return files, sheets


def unopened_sources(state):
    """Data files listed for this paper but never previewed, plus sheets never opened."""
    files, sheets = _opened(state)
    listed = {}
    for entry in state.get('tool_log') or []:
        if entry['tool'] == 'list_data_sources' and isinstance(entry.get('result'), dict):
            for s in entry['result'].get('sources', []):
                if s.get('file'):
                    listed.setdefault((s.get('url'), s['file']), s)
    out = [f"{file} ({url})" for (url, file) in listed if (url, file) not in files]
    for p in (state.get('inspection') or {}).get('previews', []):
        for sheet in p.get('sheets') or []:
            if (p.get('url'), p.get('file'), sheet) not in sheets:
                out.append(f"{p.get('file')} sheet '{sheet}' ({p.get('url')})")
    return list(dict.fromkeys(out))


def established_facts(state, owner):
    """The owner's facts that verification accepted and the Critic did not leave open."""
    from .schema import facts_of
    open_ = {u['fact'] for u in state.get('unsupported', [])} | set(state.get('unresolved', []))
    facts = state.get('facts') or {}
    return {f: facts[f]['value'] for f in facts_of(owner)
            if f in facts and f not in open_ and facts[f].get('evidence')}


def summary(state, owner):
    """Working-memory note for a recovery attempt, or '' when there is nothing to recall."""
    prior = list(prior_calls(state.get('tool_log'), owner).values())
    sources = unopened_sources(state) if owner in ('locator', 'reader') else []
    facts = established_facts(state, owner)
    if not (prior or sources or facts):
        return ''
    lines = ['WORKING MEMORY (your earlier attempts on this paper):']
    if prior:
        lines.append('Calls you already made. Repeating one returns this stored result and gains nothing; '
                     'cite its id if it supports a value, otherwise try something not listed here:')
        for entry in prior[-MAX_LISTED_CALLS:]:
            lines.append(f"  [{entry['id']}] {entry['tool']}({json.dumps(entry.get('args') or {})}) -> {_brief(entry)}")
        if len(prior) > MAX_LISTED_CALLS:
            lines.append(f"  (+{len(prior) - MAX_LISTED_CALLS} earlier calls not shown)")
    if sources:
        lines.append('Data sources listed for this paper but never opened:')
        lines += [f"  {s}" for s in sources[:MAX_LISTED_SOURCES]]
        if len(sources) > MAX_LISTED_SOURCES:
            lines.append(f"  (+{len(sources) - MAX_LISTED_SOURCES} more)")
    if facts:
        lines.append('Your facts already accepted by verification (keep them unless new evidence contradicts): '
                     + ', '.join(f"{f}={v}" for f, v in facts.items()))
    return '\n'.join(lines)
