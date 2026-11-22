"""Runs the real screening graph on the synthetic papers in tests/fixtures, with a scripted (mock)
or live model. Used by the whole-workflow tests; not a user command."""
import json
from dataclasses import dataclass, replace
from pathlib import Path

from config import Config
from core.llm import MockLLM, create_llm
from core.paper import list_paper_ids, load_paper



@dataclass
class Ctx:
    llm: object
    cfg: Config
    kb_enabled: bool = True  # This demo explicitly uses fixtures/kb_index.csv.


def make_curator(paper_id, interactive):
    gold = load_paper(paper_id)["meta"]["gold_label"]

    def answer(payload):
        print("\n" + "=" * 70 + f"\nCURATOR REVIEW ({paper_id})\n{payload['question']}\n" + "=" * 70)
        if interactive:
            return input("Press Enter to accept, or type the correct label (DE, DE-NEA, DME, NA, MO, DAI): ")
        print(f"[auto-curator] answering with gold label {gold}")
        return gold
    return answer


def check_ollama(cfg):
    """Fail early with the exact `ollama pull` commands if something is missing."""
    import ollama
    try:
        have = {m.model for m in ollama.list().models}
    except Exception as e:
        raise SystemExit(f"Cannot reach Ollama ({e}). Start it with `ollama serve`.")
    have |= {h.removesuffix(":latest") for h in have}
    tiers = list(cfg.models) if cfg.tiering else [cfg.default_tier]
    needed = {m for t in tiers for role, m in cfg.models[t].items()
              if m and (cfg.backend != 'hybrid' or role != 'reader')}
    missing = sorted(m for m in needed if m not in have)
    if missing:
        raise SystemExit("Missing models. Run:\n" + "\n".join(f"  ollama pull {m}" for m in missing))


def update_shared_index(record, record_path, out_dir, interactive):
    """Publish status after saving its record; sequential demo writers only."""
    index_path = Path(out_dir) / "paper_status_index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    review = record["review"]
    review_status = "auto_accepted"
    if record.get('review_status') == 'pending':
        review_status = ('pending_recovery' if record.get('verification_resolution', {}).get('route') == 'recovery_needed'
                         else 'pending_review')
    elif review["curator"]:
        review_status = "curator_reviewed" if interactive else "demo_auto_curator"
    elif review["required"]:
        review_status = "pending_review"
    key = record["paper"]["doi"] or record["paper_id"]
    index[key] = {
        "paper_id": record["paper_id"],
        "record_id": record["record_id"],
        "screening_label": record.get("final_label") if "final_label" in record else record["label"]["status"],
        "review_status": review_status,
        "processing_status": "screened",
        "record_path": str(record_path.relative_to(Path(out_dir))),
        "updated_at": record["created_at"],
    }
    temporary = index_path.with_suffix(".tmp")
    temporary.write_text(json.dumps(index, indent=2))
    temporary.replace(index_path)


def run(mode, paper_ids, out_dir, interactive=False, verbose=False,
        cfg=None, quiet=False):
    cfg = cfg or Config()
    if mode not in {'mock', 'ollama', 'hybrid'}:
        raise ValueError('mode must be mock, ollama or hybrid')
    if mode != 'mock' and cfg.backend != mode:
        cfg = replace(cfg, backend=mode)
    if mode != "mock":
        check_ollama(cfg)
    from screener_graph import screen_paper
    rows = []
    for pid in paper_ids:
        llm = MockLLM(cfg) if mode == "mock" else create_llm(cfg)
        ctx = Ctx(llm, cfg)
        if quiet:
            import contextlib, io
            with contextlib.redirect_stdout(io.StringIO()):
                record = screen_paper(pid, ctx, make_curator(pid, interactive))
        else:
            record = screen_paper(pid, ctx, make_curator(pid, interactive))
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        record_path = out / f"{pid}.json"
        record_path.write_text(json.dumps(record, indent=2))
        update_shared_index(record, record_path, out_dir, interactive)
        if verbose:
            print("\n".join(record["trace"]))
        rows.append(record)
    return rows
