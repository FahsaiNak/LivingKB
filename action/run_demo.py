"""Demo: the KB-maintenance agent on the REAL OPKC KB and schema.

  python run_demo.py --check                 # preflight only: files, mapping, screener output (no model, no langgraph)
  python run_demo.py --mode mock             # scripted model: the whole flow, no Ollama needed
  python run_demo.py --mode light            # the real model, LIGHT: one small call, p1 only (start here)
  python run_demo.py --mode ollama           # the real model, FULL agent (tools, verifier, retries): heavy
  python run_demo.py --mode ollama --paper p1 --interactive

  # >>> NEW: any provider (key in agent/keys.py or the environment). "--mode full" = "--mode ollama".
  python run_demo.py --mode light --provider openai                       # cheap real-model demo
  python run_demo.py --mode full  --provider openai --model gpt-4o --paper p1 --interactive
  python run_demo.py --mode full  --provider ollama --verifier-provider openai
  python run_demo.py --mode light --provider openai --base-url http://localhost:1234/v1 --model my-model

  # >>> NEW: run against the REAL screener output (opkc_v3 desk run) instead of the screener's mock demo.
  python run_demo.py --screening-dir ../desk/runs/opkc_v3 --check          # list READY papers
  python run_demo.py --screening-dir ../desk/runs/opkc_v3 --mode mock       # scripted, all READY
  python run_demo.py --screening-dir ../desk/runs/opkc_v3 --mode light --provider openai
  python run_demo.py --screening-dir ../desk/runs/opkc_v3 --paper 10.7554/elife.81849 --mode full

What it does
  1. copies the screener project into data/demo/ and runs ITS mock demo there, so it
     consumes real screener output without touching the screener's own files
  2. copies the real KB into data/demo/ and works on the copy (add --live-kb to edit
     the real file; that forces --interactive)
  3. feeds the screened papers to the agent and walks through the review step
  4. prints what changed in the KB (one cell, for a revise) and where proposals were saved

--mode light is the cheap way to see the real model's judgment on one paper:
  one model call per attempt (2 attempts at most), thinking off, a 4k context window, capped
  answer length, KB context pre-fetched by code instead of tool calls, no langgraph, and the
  model is unloaded from memory when it finishes. Validation, review and the CSV edit are the same.
  Knobs: --model qwen3:1.7b (smaller) --num-ctx --max-tokens --attempts --threads

--mode mock runs three scripted scenarios against the real KB:
  recruit   p1 (DE, new data)        -> flagged: a recruit needs essential columns; saved for manual apply
  dai       p4 (DAI)                 -> flagged: the screener's KB study is not in the real CSV
  revise    p4 re-pointed at a real study -> one real cell is changed, nothing else

--screening-dir points the demo at an existing screener output folder (e.g. the opkc_v3 desk
run) instead of running the screener's own mock demo. Those papers are keyed by DOI and are
real DE papers, so each READY paper gets a scripted recruit proposal (mock) or the real model
(light/full). --paper then takes a DOI key or "all" (the READY set). The folder is copied first;
the real output is never modified.

Needs ../KB/opkc/opkc.csv and ../KB/opkc/schema.json (or --kb / --schema, or OPKC_KB_PATH / OPKC_SCHEMA_PATH).
The screener project is found at ../screening (or --screening-project / SCREENING_PROJECT).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

SCRATCH = ROOT / "data" / "demo"


def say(title):
    print("\n" + "=" * 78 + f"\n{title}\n" + "=" * 78)


def pick(arg, env, default):
    path = Path(arg or os.environ.get(env) or default)
    return path if path.is_absolute() else (ROOT / path)


# ------------------------------------------------------------ preflight
def need_file(path, what, hint):
    if not path.exists():
        raise SystemExit(f"Missing {what}: {path}\n  {hint}")


def check_ollama(model):
    try:
        import ollama
    except ImportError:
        raise SystemExit("The ollama package is not installed: python -m pip install -r requirements.txt")
    try:
        have = {m.model for m in ollama.list().models}
    except Exception as e:
        raise SystemExit(f"Cannot reach Ollama ({e}). Start it with `ollama serve`.")
    have |= {h.removesuffix(":latest") for h in have}
    if model not in have:
        raise SystemExit(f"Model missing. Run:  ollama pull {model}")


# >>> NEW: preflight for any provider (Ollama: server + model; hosted: an API key or custom URL)
def check_backend(role="main"):
    from agent import settings
    provider, model = settings.provider(role), settings.model_name(role)
    if provider == "ollama":
        return check_ollama(model)
    if not settings.api_key(role) and not settings.base_url(role):
        raise SystemExit(f"No API key for provider '{provider}'. Paste it into agent/keys.py "
                         f"or set {settings.KEY_ENV[provider]}.")


def overview():
    from agent import columns, database as db
    df = db.load_kb()
    say("The real KB and schema")
    print(f"KB: {len(df):,} rows x {df.shape[1]} columns | {df['StudyID'].nunique()} studies | "
          f"{df['DOI'].nunique()} DOIs")
    print("pathogens:", ", ".join(f"{k} ({v:,})" for k, v in df["Pathogen"].value_counts().items()))
    schema = columns.load_schema()
    print("\nThe agent reads the schema's names but edits the CSV's. Translation it applies:")
    for field, spec in schema["fields"].items():
        print(f"  [{spec['tier']:<10}] {field:<20} -> {', '.join(columns.SCHEMA_TO_CSV[field])}")
    unmapped = set(df.columns) - {c for v in columns.SCHEMA_TO_CSV.values() for c in v} - set(columns.CSV_ONLY)
    if unmapped:
        print("\nWARNING: CSV columns the agent has no mapping for:", ", ".join(sorted(unmapped)))
    return df


def screener_output(project, dest):
    need_file(project / "run_demo.py", "screener project", "Set --screening-project or SCREENING_PROJECT.")
    central = dest.parent / "KB/opkc"
    central.mkdir(parents=True, exist_ok=True)
    shutil.copy(project.parent / "KB/opkc/schema.json", central / "schema.json")
    shutil.copytree(project, dest, ignore=shutil.ignore_patterns(
        ".venv", "venv", "outputs", "__pycache__", ".pytest_cache"))
    proc = subprocess.run([sys.executable, "run_demo.py", "--mode", "mock"], cwd=dest,
                          capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        raise SystemExit("The screener's own mock demo failed:\n" + proc.stdout[-1500:] + proc.stderr[-1500:])
    need_file(dest / "outputs" / "paper_status_index.json", "screener output", "The screener wrote nothing.")


# >>> NEW: use an existing screener output folder (e.g. opkc_v3) instead of the screener's mock demo.
def prepare_screening_dir(src, dest):
    """Copy an existing screener output folder and seed its status index.

    The opkc_v3 desk run is raw envelopes with no paper_status_index.json. Seeding it
    once (from intake's scan) lets the agent resolve every DOI key across sequential
    runs; without it, load_index stops scanning after the first status write-back."""
    from agent import intake
    src = Path(src)
    if not src.is_dir() or not any(src.glob("*.json")):
        raise SystemExit(f"No screener output at {src} (expected *.json envelopes). Set --screening-dir.")
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns(
        ".venv", "venv", "__pycache__", ".pytest_cache"))
    index = intake.load_index(str(dest))
    index_path = (dest / "outputs" / "paper_status_index.json") if (dest / "outputs").is_dir() \
        else (dest / "paper_status_index.json")
    index_path.parent.mkdir(parents=True, exist_ok=True)
    if not index_path.exists():
        index_path.write_text(json.dumps(index, indent=2))
    return index


def ready_keys(sd, requested):
    """READY DOI keys for an opkc_v3-style folder; 'all' = every READY paper."""
    from agent import intake
    ready, skipped = intake.list_ready(str(sd))
    if requested and requested != "all":
        if requested not in ready:
            why = dict(skipped).get(requested, "not in the READY set")
            raise SystemExit(f"{requested}: not ready for maintenance ({why}). "
                             f"READY keys:\n  " + "\n  ".join(ready))
        return [requested]
    if not ready:
        raise SystemExit("No READY papers in this screener output (nothing labelled DE and auto-accepted).")
    return ready


# ------------------------------------------------------------ driving the agent
def index_of(sd):
    for path in (sd / "outputs" / "paper_status_index.json", sd / "paper_status_index.json"):
        if path.exists():
            return json.loads(path.read_text())
    return json.loads((sd / "outputs" / "paper_status_index.json").read_text())   # raise the usual error


def key_of(sd, paper_id):
    return next(k for k, e in index_of(sd).items() if e["paper_id"] == paper_id)


def record_of(sd, paper_id):
    return json.loads((sd / "outputs" / f"{paper_id}.json").read_text())


def reset_status(sd, key):
    """Put a paper back in the queue (scratch copy only), so one paper can play two scenarios."""
    path = sd / "outputs" / "paper_status_index.json"
    idx = json.loads(path.read_text())
    entry = idx[key]
    entry["processing_status"] = "screened"
    for k in [k for k in entry if k.startswith("kb_")]:
        del entry[k]
    path.write_text(json.dumps(idx, indent=2))


def drive(rm, sd, key, interactive, approve=True):
    """Run one paper; if it pauses for review, answer it (or let the user, if interactive)."""
    rm.run_screened(sd, key, allow_demo=True, interactive=interactive)
    entry = index_of(sd)[key]
    if entry["processing_status"] == "kb_review_pending":
        print(f"\n[demo] auto-{'approving' if approve else 'rejecting'} (pass --interactive to decide yourself)")
        rm.resume(entry["kb_thread_id"], "approve" if approve else "reject")
    return index_of(sd)[key]


def run_mock(rm, mg, sd, df, interactive):
    from agent import database as db, scripted

    say("Scenario 1 of 3: recruit  (p1, label DE)")
    scripted.install(mg, [scripted.recruit_proposal(record_of(sd, "p1"))])
    drive(rm, sd, key_of(sd, "p1"), interactive)

    say("Scenario 2 of 3: dai  (p4, label DAI)")
    scripted.install(mg, [scripted.no_action_proposal()])
    drive(rm, sd, key_of(sd, "p4"), interactive)

    say("Scenario 3 of 3: revise a real row  (p4 re-pointed at a real KB study)")
    row = db.find_unique_row(df)
    path = sd / "outputs" / "p4.json"
    rec = json.loads(path.read_text())
    rec["kb_match"].update(study_id=row["StudyID"], doi=row["DOI"], cohort=None,
                           title=f"{row['StudyID']} (a real KB study)")
    path.write_text(json.dumps(rec))
    key = key_of(sd, "p4")
    reset_status(sd, key)
    old, new = row["BiomarkerQuantity"], db.bump(row["BiomarkerQuantity"])
    print(f"Target: {db.identity_match(row)}   BiomarkerQuantity {old} -> {new}")
    scripted.install(mg, [scripted.revise_proposal(rec, db.identity_match(row), "Biomarker Quantity", old, new)])
    drive(rm, sd, key, interactive)


def run_ollama(rm, sd, paper, interactive):
    papers = ["p1", "p4"] if paper == "all" else [paper]
    for pid in papers:
        say(f"The real model on {pid}")
        drive(rm, sd, key_of(sd, pid), interactive)


# >>> NEW: opkc_v3-style folder (DOI keys, real DE papers) for each model mode.
def run_opkc_v3_mock(rm, mg, sd, keys, interactive):
    from agent import intake, scripted
    for i, key in enumerate(keys, 1):
        item = intake.load_intake(str(sd), key)
        say(f"READY paper {i} of {len(keys)}: {key}  (label {item.record['label']['status']}, scripted recruit)")
        scripted.install(mg, [scripted.recruit_proposal(item.record)])
        drive(rm, sd, key, interactive)


def run_opkc_v3_ollama(rm, sd, keys, interactive):
    for i, key in enumerate(keys, 1):
        say(f"The real model on READY paper {i} of {len(keys)}: {key}")
        drive(rm, sd, key, interactive)


def run_light(sd, a, model, keys=None):
    from agent import light, settings   # >>> CHANGED: + settings
    # >>> CHANGED: was light.ollama_ask(...). make_ask picks the provider; num_ctx / threads only apply to Ollama.
    ask = light.make_ask(num_ctx=a.num_ctx or 4096, max_tokens=a.max_tokens, threads=a.threads)
    # >>> NEW: opkc_v3 passes DOI keys directly; the synthetic demo maps p1/p4 to keys.
    targets = keys if keys is not None else [key_of(sd, pid) for pid in (["p1", "p4"] if a.paper == "all" else [a.paper])]
    try:
        for key in targets:
            say(f"The real model ({model}), light run on {key}")
            out = light.run_light(sd, key, ask=ask, attempts=a.attempts, interactive=a.interactive,
                                  proposals_dir=SCRATCH / "proposals")
            u = out["usage"]
            print(f"\n[light] cost: {u['calls']} model call(s), {u['prompt_tokens']:,} prompt + "
                  f"{u['output_tokens']:,} output tokens, {u['seconds']:.1f} s of model time")
    finally:
        if settings.provider() == "ollama":   # >>> CHANGED: only Ollama keeps a model in local memory
            light.unload(model)
            print(f"\n[light] unloaded {model} from memory")


def summarize(sd, kb_src, kb_work, live_kb, highlight=("p1", "p4"), only_keys=None):
    from agent import database as db
    say("Summary")
    index = index_of(sd)
    # opkc_v3: report only the papers we acted on (the folder also holds many
    # not-ready papers from intake's scan, which we never touched).
    keys = only_keys if only_keys is not None else list(index)
    for key in keys:
        e = index.get(key)
        if e is None:
            continue
        if only_keys is not None or e["processing_status"] != "screened" or e.get("paper_id") in highlight:
            name = e.get("paper_id") or e.get("doi") or key
            print(f"  {name:<28} screened as {e.get('screening_label'):<7} -> {e['processing_status']}")
    proposals = sorted((SCRATCH / "proposals").glob("*.json")) if (SCRATCH / "proposals").exists() else []
    print("\nProposals saved:", *[f"\n  {p}" for p in proposals] if proposals else ["(none)"])
    if live_kb:
        print("\nThe REAL KB was edited in place; review it with git diff.")
        return
    d = db.diff_kb(kb_src, kb_work)
    print(f"\nKB changes vs the real file: {d['changed_cells']} cell(s) across {d['rows_after']:,} rows")
    for ex in d.get("examples", []):
        print(f"  {ex['StudyID']} row {ex['row']}: {ex['column']}  {ex['old']!r} -> {ex['new']!r}")
    print(f"The real KB at {kb_src} was not touched.")


# ------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["mock", "light", "full", "ollama"], default="mock",
                    help="'full' (alias 'ollama') = the full agent with tools and verifier")   # >>> CHANGED: + full
    ap.add_argument("--paper", default=None,
                    help="p1/p4/all for the synthetic demo; a DOI key or 'all' with --screening-dir "
                         "(default: p1 for light, all otherwise)")
    # >>> NEW: provider flags (keys are never flags: use agent/keys.py or the environment)
    ap.add_argument("--provider", choices=["ollama", "openai", "anthropic"], help="default: $KB_PROVIDER or ollama")
    ap.add_argument("--base-url", help="custom endpoint: OpenAI-compatible server or remote Ollama")
    ap.add_argument("--verifier-provider", choices=["ollama", "openai", "anthropic"], help="full mode: separate verifier")
    ap.add_argument("--verifier-model", help="full mode: separate verifier model")
    ap.add_argument("--model", help="model name (default $KB_MODEL or the provider's default), "
                                    "e.g. qwen3:1.7b for Ollama, gpt-4o-mini for OpenAI")   # >>> CHANGED: help text
    ap.add_argument("--num-ctx", type=int, help="context window in tokens (light default 4096, ollama 16384)")
    ap.add_argument("--max-tokens", type=int, default=700, help="light mode: cap on tokens per answer")
    ap.add_argument("--attempts", type=int, default=2, help="light mode: model attempts per paper")
    ap.add_argument("--threads", type=int, help="light mode: limit CPU threads Ollama uses")
    ap.add_argument("--kb", help="KB CSV (default ../KB/opkc/opkc.csv)")
    ap.add_argument("--schema", help="schema JSON (default ../KB/opkc/schema.json)")
    ap.add_argument("--screening-project", help="screener project folder (default ../screening)")
    ap.add_argument("--screening-dir", help="use an existing screener output folder (e.g. "
                                            "../desk/runs/opkc_v3) instead of the screener's mock demo")
    ap.add_argument("--interactive", action="store_true", help="you approve or reject each proposal")
    ap.add_argument("--live-kb", action="store_true", help="edit the REAL KB file (forces --interactive)")
    ap.add_argument("--check", action="store_true", help="preflight only; no model, no langgraph needed")
    a = ap.parse_args()
    a.paper = a.paper or ("p1" if a.mode == "light" else "all")
    if not a.screening_dir and a.paper not in ("p1", "p4", "all"):
        ap.error("--paper must be p1, p4 or all for the synthetic demo (use --screening-dir to run by DOI key)")
    if a.mode == "ollama":                  # >>> NEW: "ollama" is the old name of "full"
        a.mode = "full"
    for value, env in ((a.provider, "KB_PROVIDER"), (a.model, "KB_MODEL"), (a.base_url, "KB_BASE_URL"),
                       (a.verifier_provider, "KB_VERIFIER_PROVIDER"), (a.verifier_model, "KB_VERIFIER_MODEL")):
        if value:                           # >>> NEW: flags win over keys.py / .env / the shell
            os.environ[env] = value
    if a.mode == "mock":
        # >>> NEW: the mock model is scripted, so never build (or need a key for) a hosted model.
        # Constructing ChatOllama does not connect to a server.
        os.environ["KB_PROVIDER"] = os.environ["KB_VERIFIER_PROVIDER"] = "ollama"
    if a.num_ctx and a.mode == "full":      # >>> CHANGED: was a.mode == "ollama"
        os.environ["KB_NUM_CTX"] = str(a.num_ctx)

    kb_src = pick(a.kb, "OPKC_KB_PATH", ROOT.parent / "KB/opkc/opkc.csv")
    schema = pick(a.schema, "OPKC_SCHEMA_PATH", ROOT.parent / "KB/opkc/schema.json")
    project = pick(a.screening_project, "SCREENING_PROJECT", ROOT.parent / "screening")
    need_file(kb_src, "KB", "Put your KB at ../KB/opkc/opkc.csv or pass --kb.")
    need_file(schema, "schema", "Put your schema at ../KB/opkc/schema.json or pass --schema.")

    shutil.rmtree(SCRATCH, ignore_errors=True)
    SCRATCH.mkdir(parents=True)
    kb_work = kb_src if a.live_kb else SCRATCH / "opkc.csv"
    if not a.live_kb:
        shutil.copy(kb_src, kb_work)
    else:
        a.interactive = True
        print(f"--live-kb: approved revisions will be written to {kb_src}")

    os.environ.update(OPKC_KB_PATH=str(kb_work), OPKC_SCHEMA_PATH=str(schema),
                      KB_PROPOSALS_DIR=str(SCRATCH / "proposals"),
                      KB_CHECKPOINT_DB=str(SCRATCH / "checkpoints.sqlite"))

    df = overview()
    sd = SCRATCH / "screening"
    v3_keys = None
    if a.screening_dir:
        src = pick(a.screening_dir, "SCREENING_DIR", a.screening_dir)
        say(f"Screener output (copied from {src})")
        prepare_screening_dir(src, sd)
        v3_keys = ready_keys(sd, a.paper)
        index = index_of(sd)
        print(f"  {len(index)} papers; {len(v3_keys)} READY to act on:")
        for key in v3_keys:
            print(f"    {key}  ({index[key]['screening_label']}, review={index[key]['review_status']})")
    else:
        say("Screener output (its own mock demo, run in a scratch copy)")
        screener_output(project, sd)
        for e in index_of(sd).values():
            print(f"  {e['paper_id']:<4} {e['screening_label']:<7} review={e['review_status']}")
    if a.check:
        print("\nPreflight OK: KB, schema and screener output are all readable.")
        return

    from agent import llm, settings          # >>> CHANGED: always imported (was inside the if)
    if a.mode in ("light", "full"):
        check_backend("main")                 # >>> CHANGED: was check_ollama(settings.model_name())
        if a.mode == "full":
            if (settings.provider("verifier"), settings.model_name("verifier")) != \
                    (settings.provider("main"), settings.model_name("main")):
                check_backend("verifier")
            print(f"\n[demo] model: {llm.describe('main')} | verifier: {llm.describe('verifier')}")
        else:
            print(f"\n[demo] model: {llm.describe('main')}")
    if a.mode == "light":
        run_light(sd, a, settings.model_name(), keys=v3_keys)
    else:
        import maintain_graph
        import run_maintenance
        if v3_keys is not None:
            if a.mode == "mock":
                run_opkc_v3_mock(run_maintenance, maintain_graph, sd, v3_keys, a.interactive)
            else:
                run_opkc_v3_ollama(run_maintenance, sd, v3_keys, a.interactive)
        elif a.mode == "mock":
            run_mock(run_maintenance, maintain_graph, sd, df, a.interactive)
        else:
            run_ollama(run_maintenance, sd, a.paper, a.interactive)
    summarize(sd, kb_src, kb_work, a.live_kb, only_keys=v3_keys)


if __name__ == "__main__":
    main()
