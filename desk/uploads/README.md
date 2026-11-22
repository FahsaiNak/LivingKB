# Uploads

Drop the PDF for a requested paper here, named `<paper_id>.pdf`.

- `open/` lists the papers still waiting for a PDF.
- `../status.md` has the summary of what is owed.

Then, from the repository root:

```sh
python agents/retrieval/tool.py submit-dir --provided-by "Your Name" --version published
```
