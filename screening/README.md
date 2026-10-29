# Screening demo

This demo screens papers for the Open Pathogen Kinetics Commons (OPKC) and records whether they contain useful individual-level pathogen kinetics data. It uses LangGraph to coordinate agents, with local Ollama models or scripted mock responses.

The first-demo goal is to exercise the complete screening process: gather evidence, check it, resolve disagreements, request review when needed, and save a decision. It includes five synthetic papers; downstream recruitment, revision, and publication workflows are not implemented yet.

## Screening process

1. **Route and plan.** The Router makes an initial assessment. Confident assessments take a shorter path; otherwise, the Planner assigns evidence-gathering work.
2. **Gather evidence.** The Reader checks the study and data granularity, the Locator checks data existence and access, and the Librarian checks relationships to existing KB studies. The shorter path still runs the Librarian.
3. **Verify.** Code checks quotes and tool references, then applies the label rules. Unsupported facts can send the paper back for another attempt.
4. **Challenge.** The Critic reviews the label-deciding facts. Valid challenges return to their owners to defend or revise; invalid challenges remain unresolved for review.
5. **Decide review.** The gate accepts the screening decision automatically or asks the curator to review it. KB matches and unresolved issues require review. Auto-accepting an exclusion label accepts the exclusion decision.
6. **Save and hand off.** The final record is saved before its entry is updated in the shared paper-status index.

```mermaid
flowchart TD
    START([START]) --> router{router}
    router -- full loop --> planner[planner]
    router -- fast path --> librarian[librarian]

    subgraph evidence[Evidence agents — selected agents run in parallel]
        reader[reader]
        locator[locator]
        librarian
    end

    planner --> reader
    planner --> locator
    planner --> librarian
    reader -- extract --> verifier[verifier]
    locator -- extract --> verifier
    librarian -- extract --> verifier

    verifier -- retry unsupported facts --> planner
    verifier -- initial fact review --> critic[critic]
    critic -- challenge Reader --> reader
    critic -- challenge Locator --> locator
    critic -- challenge Librarian --> librarian
    reader -. defend .-> critic
    locator -. defend .-> critic
    librarian -. defend .-> critic
    critic -- review finished --> verifier

    verifier -- review complete or retries exhausted --> gate{gate}
    gate -- auto-accept --> finalize[finalize]
    gate -- review required --> curator[curator — interrupt and resume]
    curator --> finalize
    finalize --> END([END])
```

`finalize` builds the record. After the graph ends, `run_demo.py` saves it and updates the shared status index.

Labels are `DE`, `DE-NEA`, `DME`, `DME*`, `DAI`, `NA`, and `MO`. Their rules live in [core/rules.py](core/rules.py). The complete execution graph is in [screener_graph.py](screener_graph.py).

## Inputs and outputs

The demo reads paper text and metadata from `fixtures/`, along with simulated repository results and a read-only study KB index.

Each run produces:

- **`outputs/<paper>.json`:** the screening label, supporting facts and evidence, review decision, and execution trace. The format is defined by [the Screening Record schema](schemas/screening_record.schema.json).
- **`outputs/paper_status_index.json`:** the latest screening status and a link to each saved record, for other workflows to read. This is separate from the study KB: screening does not mean ingestion or publication.

The shared index supports sequential writers. Concurrent workflows would need locking or a database.

## Run the demo

From the LivingKB repository root:

```sh
cd screening
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

python run_demo.py --mode mock --verbose
python -m pytest -q
```

For a real-model run, start Ollama and pull the small-tier models:

```sh
ollama pull granite4.1:3b
ollama pull qwen3:4b
ollama pull gemma4:12b
python run_demo.py --mode ollama --no-tiers --verbose
```

Use `--paper p2` to run one paper and `--interactive` to answer curator questions yourself. Model settings are in [config.py](config.py). `evaluate.py` compares routing strategies.

## Demo limits

Mock responses test workflow paths, not model accuracy. Real models can misinterpret evidence, and the verifier checks citation validity rather than proving every interpretation.

Without `--interactive`, curator questions are answered automatically using the expected fixture label. These decisions are marked `demo_auto_curator` in the shared index. Use `label.derived` to assess the agents before curator correction; `label.status` is the final recorded decision.
