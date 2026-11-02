# Empty model responses: diagnosis, 2 November 2026

**Confirmed immediate cause: Ollama's Metal GPU backend ran out of memory, remained in an error state, and subsequent calls failed.** The screening client reported the empty returned content as malformed JSON and retried the same backend. The desk continued to the remaining papers, producing ten screening failures rather than completed records.

This diagnosis uses the original completed run `screening/outputs/opkc-source-relevance-screening-20261102`, server log `/Users/fana6609/.ollama/logs/server.log`, installed client code and an offline response replay. It does not change predictions or rerun the benchmark.

## Evidence and timing

All times below are America/Denver (MST); add seven hours for benchmark event timestamps.

| Time | Evidence |
|---|---|
| 12:19:57 | Scheduler loaded Qwen3:4b (model blob `3e4cb141…`), with 16,384-token context; its GPU KV buffer is 2,304 MiB. |
| 12:21:41 | Scheduler allowed Granite4.1:3b (blob `662b0626…`) alongside existing models. Log reports 24.0 GiB system RAM, 5.2 GiB free and 0 B free swap. |
| 12:21:42 | Server reports `loaded runners count=3`: Granite, Qwen and Gemma4:12b. All use 16K contexts and one request slot each. |
| 12:23:54–12:23:56 | First GPU failure in this run window: `kIOGPUCommandBufferCallbackErrorOutOfMemory`, followed by `backend is in error state from a previous command buffer failure - recreate the backend to recover`, and `send_error: ... Compute error.` The `/api/chat` access log nevertheless reports HTTP 200. |
| 12:23:59 | First application-level failure: Reader for `10.1038/s41467-025-61553-z`; Locator follows at 12:24:02. |
| 12:24–12:27 | Same pattern affects ten consecutive prepared papers: both Qwen Reader and Locator fail, totaling 20 logical failure events. Granite calls still complete. |
| 12:32:09 | Server later logs a runner terminated with `signal: killed`. This is after the benchmark ended and is not the initiating event. |

Relevant original server-log lines: 413695–413935 (Qwen load), 414025–414259 (third runner/memory), 415210–415271 (first GPU failure/HTTP 200). Repeated Metal allocation failures continue through the failed cohort.

The first failing task has only 1,223 prompt tokens; it is not a 16K prompt overflow. Increasing the output-token limit would not repair this compute failure.

## Confirmed application behavior

In [core/llm.py](../../screening/core/llm.py), lines 76–97, empty `message.content` goes to `json.loads`, then the same model/backend is called again. There is no backend reset, backoff or unhealthy-service check. The fallback at lines 80–81 also treats every Ollama `ResponseError` as if the model might not support the thinking switch; compute/resource errors should not take that fallback.

An offline stub returning the observed signature (`content=''`, `done_reason=None`, `eval_count=None`) reproduced the exact benchmark error and two calls to the same client. This verifies the misleading application classification, without deliberately recreating GPU exhaustion.

Installed Python SDK: 0.6.3. Its non-streaming path checks HTTP status and parses a typed response; its streaming path explicitly checks per-message `error`. The original raw HTTP response bodies were not saved, so their exact serialization and any SDK contribution cannot be conclusively reconstructed. Server compute errors plus application empty content are directly recorded; an error-only HTTP body is not assumed.

Read-only local API checks during diagnosis report Ollama 0.40.12 and `models: []`. No restart, unload, generation request or service configuration change was made.

## Memory pressure: supported contributor, not proven leak

Three resident models, 16K context buffers and runtime prompt caching created substantial memory demand on a 24 GiB unified-memory machine. The Qwen prompt-cache log around the failure reports approximately 3,113 MiB of cached state. The scheduler had repeatedly evicted models for low memory earlier in the run, then admitted a third runner before the failure. These are strong contributing indicators; they do not identify which allocation or other process exhausted the final available memory, nor prove a memory leak.

`OLLAMA_NUM_PARALLEL=1` was already set. That limits requests per model; it does not limit the number of loaded models. Changing only that setting to 1 would not address the observed multi-model residency.

## Recommended repair, not applied

- [ ] Limit resident models to one (`OLLAMA_MAX_LOADED_MODELS=1`) and serialize model calls across owners for this machine. Retain existing model choices, prompts, 16K context and label rules initially; expect slower model switching. Model residency and request parallelism are distinct controls in the [official Ollama FAQ](https://docs.ollama.com/faq#how-does-ollama-handle-concurrent-requests).
- [ ] Distinguish empty/incomplete backend responses and compute/OOM errors from malformed generated JSON; restrict the thinking fallback to an explicit unsupported-option error.
- [ ] Add bounded backend recovery and a run-level stop on repeated service failure, preserving completed records and remaining targets. Avoid silently advancing through a known unhealthy model service.
- [ ] Verify a representative failed paper in a separate diagnostic run before retrying the ten failed targets. Preserve the original run and compare retry provenance explicitly.

No runtime fix was applied under this diagnosis request. Original benchmark outputs and the original 134-paper summary remain unchanged. This document supplements the earlier report's then-unconfirmed runtime cause.
