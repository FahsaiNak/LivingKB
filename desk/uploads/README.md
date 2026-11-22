# PDF uploads

Retrieval creates a pending request when it cannot obtain full text. Request
files and the desk-wide status summary are generated during execution and are
absent until papers are processed.

1. Inspect requests from the repository root:

   ```sh
   python agents/retrieval/tool.py requests
   ```

2. Place the requested PDF in this folder, preferably named with its paper ID
   followed by `.pdf`. The PDF is supplied by the curator; none is included here.
3. Submit and validate the dropped PDFs:

   ```sh
   python agents/retrieval/tool.py submit-dir --provided-by "Your Name" --version published
   ```

The tool matches document identity to a pending request; the filename is only a
hint. Accepted submissions are stored in the shared inbox and their request/drop
moves to the generated `done/` area. A rejected drop stays available for correction,
and a snapshot is retained in the generated `rejected/` area. Pending requests
remain in `open/`.

For accepted manuscripts, preprints, version overrides or chapter page ranges,
see [retrieval commands](../../agents/retrieval/README.md). Resume the named
screening run after accepted submissions are ready.
