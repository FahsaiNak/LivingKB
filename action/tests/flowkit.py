"""Builds the graph-under-test with a scripted model; shared by the graph-flow test files."""
import importlib
from types import SimpleNamespace

import helpers
from agent import scripted


def make_flow(monkeypatch, tmp_path, screener_output):
    # paths are read at import time, so set them first and reload
    monkeypatch.setenv("KB_CHECKPOINT_DB", str(tmp_path / "checkpoints.sqlite"))
    monkeypatch.setenv("KB_PROPOSALS_DIR", str(tmp_path / "proposals"))
    import maintain_graph, run_maintenance
    importlib.reload(maintain_graph)
    importlib.reload(run_maintenance)
    monkeypatch.setattr(maintain_graph, "verify_proposal", scripted.approving_verifier)

    def install(proposals, tool_call=None):
        agent, proposer = scripted.make_fakes(proposals, tool_call)
        monkeypatch.setattr(maintain_graph, "llm_with_tools", agent)
        monkeypatch.setattr(maintain_graph, "proposal_llm", proposer)
        monkeypatch.setattr(maintain_graph, "table_llm", proposer)
        return agent, proposer

    def run(pid, allow_demo=False):
        key = helpers.doi(screener_output, pid)
        run_maintenance.run_screened(screener_output, key, allow_demo=allow_demo)
        return key, helpers.index(screener_output)[key]

    return SimpleNamespace(root=screener_output, rm=run_maintenance, mg=maintain_graph,
                           install=install, run=run, proposals=tmp_path / "proposals")
