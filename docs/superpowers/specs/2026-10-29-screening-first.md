# Screening-first workflow

Approved direction: start from the 134-paper screening desk, require full-text preparation as a tool, then run screening. Retrieval is a reusable capability rather than a separate deciding agent.

The desk exposes DOI and title only. Human statuses stay in an evaluator-only sidecar; IDED and MA are preserved but not coerced into screening labels. DIGESTED maps to DE only during evaluation. Known papers are valid inputs, with no retrieval novelty gate.

Preparation resolves full text through existing PMC/Europe PMC/preprint/publisher routes, converts and validates it, and publishes Markdown, metadata and papers.json only on success. Reuse valid content by hash; remove invalid cache entries before retrying. Failure produces a preparation outcome, not a screening rejection. Acquisition-only low-fidelity text is never screening input.

The screening graph reads external validated papers and uses live acquisition tools for repository evidence. Preserve the synthetic demo and its fixtures. Real runs never use the demo gold-answer curator; noninteractive escalations remain pending review. Reuse the retrieval capability through a JSON subprocess interface because both existing stages expose incompatible top-level core packages; avoid a broad import refactor.

A required LangGraph preparation node precedes every model call. Save per-paper records, failures and a batch summary. Evaluation reads labels only after predictions and includes preparation failures in end-to-end counts. Do not claim all 134 papers are processable or scientifically screened from preparation tests alone.
