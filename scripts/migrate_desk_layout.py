#!/usr/bin/env python3
"""One-time migration of desk/ from the old layout to uploads/ and paper-named runs (spec §4).

Dry run by default; --apply makes the changes. Idempotent per file: a move whose target already holds
the same bytes, or a value already in the new form, is skipped. That also covers the cluster after
`git pull`, where the tracked JSONs are migrated but the untracked PDFs are still in the old folders.

    .venv/bin/python scripts/migrate_desk_layout.py [--desk desk] [--desk-order scripts/hpc/opkc_desk.json] [--apply]

Steps: 1 requests, 2 accepted/rejected/unused human PDFs (meta, papers.json and request rewrites),
3 drops, 4 runs (except legacy), 5 remove the empty old folders and regenerate status.csv.
Afterwards every human-PDF paper is re-checked with retrieval's cache check (_cached).
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from KB.opkc import desk_layout  # noqa: E402

RUN_FILES = ['summary.json', 'run_configuration.json', 'index.csv', 'index_with_human.csv', 'human_tasks.md',
             'recovery_tasks.md', 'label_disagreements.md', 'evaluation.json', 'action_queue.txt',
             'paper_status_index.json']
TASK_FILES = ['human_tasks.md', 'recovery_tasks.md']
PLACEHOLDERS = {'.gitkeep', '.DS_Store', 'README.txt'}
NNN = re.compile(r'\d{3}')


def run_desk_processes():
    """pids of running run_desk.py processes, or '' if none."""
    found = subprocess.run(['pgrep', '-f', 'run_desk.py'], capture_output=True, text=True)
    return found.stdout.strip() if found.returncode == 0 else ''


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def entry_pid(row):
    """Requested-DOI paper ID of a run entry or summary row."""
    doi = (row.get('preparation') or {}).get('requested_doi') or row.get('doi')
    if doi:
        return desk_layout.paper_id_for(doi)
    return desk_layout.url_slug(row['url']) if row.get('url') else None


class Migration:
    def __init__(self, desk, desk_order):
        self.desk, self.inbox, self.desk_order = desk, desk / 'inbox', desk_order
        self.uploads = desk_layout.uploads_dir(self.inbox)
        self.ops, self.refusals = [], []
        self.docs, self.texts, self.dirty = {}, {}, set()   # keyed by final path
        self.origin = {}     # final path -> where the bytes are now (planned moves)
        self.gone = set()    # current paths that the plan moves or removes

    # ---- planning helpers -----------------------------------------------------------------

    def rel(self, path):
        path = Path(path)
        return path.relative_to(self.desk).as_posix() if path.is_relative_to(self.desk) else str(path)

    def say(self, line):
        print(line)

    def refuse(self, why):
        self.refusals.append(why)
        self.say(f'REFUSE {why}')

    def exists(self, path):
        return path in self.origin or (path.exists() and path not in self.gone)

    def move(self, src, dst, expect_sha=None):
        """Plan src -> dst. Returns True when dst will hold the bytes (moved now or earlier)."""
        src_here = src.exists() and src not in self.gone
        if dst in self.origin:
            self.refuse(f'two files would move to {self.rel(dst)}')
            return False
        if src_here and dst.exists():
            if sha256(src) != sha256(dst):
                self.refuse(f'{self.rel(dst)} exists with different content than {self.rel(src)}')
                return False
            self.ops.append(('remove', src))
            self.gone.add(src)
            self.say(f'REMOVE {self.rel(src)} (same sha256 as {self.rel(dst)})')
            return True
        if src_here:
            self.ops.append(('move', src, dst))
            self.gone.add(src)
            self.origin[dst] = src
            self.say(f'MOVE {self.rel(src)} -> {self.rel(dst)}')
            return True
        if dst.exists():
            if expect_sha and sha256(dst) != expect_sha:
                self.refuse(f'{self.rel(dst)} exists but its sha256 is not {expect_sha[:16]}…')
                return False
            self.say(f'SKIP (already migrated) {self.rel(dst)}')
            return True
        self.say(f'MISSING {self.rel(src)} (wanted at {self.rel(dst)})')
        return False

    def doc(self, final):
        if final not in self.docs:
            self.docs[final] = json.loads(self.origin.get(final, final).read_text())
        return self.docs[final]

    def set(self, final, holder, key, new, label):
        old = holder.get(key)
        if old == new:
            return
        holder[key] = new
        self.dirty.add(final)
        self.say(f'REWRITE {self.rel(final)} {label}: {old} -> {new}')

    # ---- step 1: requests -----------------------------------------------------------------

    def requests(self):
        self.reqs = {}
        for path in sorted((self.inbox / 'full_text_requests').glob('*.json')):
            data = json.loads(path.read_text())
            final = desk_layout.request_file(self.inbox, path.stem, data['status'])
            if self.move(path, final):
                self.doc(final)
                self.reqs[path.stem] = final
        for state in ('open', 'done'):
            for path in sorted((self.uploads / state).glob('*.json')):
                if path.stem not in self.reqs:
                    self.say(f'SKIP (already migrated) {self.rel(path)}')
                    self.reqs[path.stem] = path
                    self.doc(path)
        for final in self.reqs.values():
            prepared = self.doc(final).get('prepared') or {}
            if '/full_text_requests/' in (prepared.get('human_request_file') or ''):
                self.set(final, prepared, 'human_request_file', str(final.resolve()), 'prepared.human_request_file')

    # ---- step 2: human PDFs ---------------------------------------------------------------

    def human_pdfs(self):
        papers_path = self.inbox / 'papers.json'
        papers = self.doc(papers_path) if papers_path.exists() else {}
        accepted, by_sha, self.human_rows = {}, {}, []
        for pid, row in papers.items():
            sub = (row.get('retrieval') or {}).get('human_submission')
            if not sub:
                continue
            self.human_rows.append(pid)
            sha = sub['source_hash'].removeprefix('sha256:')
            pages = (sub.get('extracted_from') or {}).get('pdf_pages')
            new_rel = desk_layout.human_pdf_rel(pid, sha, pages)
            old_rel = f'human_submissions/{sha}/source.pdf'
            if sub['source_pdf'] not in (old_rel, new_rel):
                self.say(f'LEAVE papers.json {pid}: unexpected source_pdf {sub["source_pdf"]}')
                continue
            if self.move(self.inbox / old_rel, self.inbox / new_rel, expect_sha=sha):
                by_sha[sha] = new_rel
            accepted[old_rel] = new_rel
            self.set(papers_path, sub, 'source_pdf', new_rel, f'{pid} retrieval.human_submission.source_pdf')
            meta_path = self.inbox / row['meta']
            meta_sub = (self.doc(meta_path).get('retrieval') or {}).get('human_submission')
            if meta_sub is None:
                self.say(f'LEAVE {self.rel(meta_path)}: no retrieval.human_submission')
            else:
                self.set(meta_path, meta_sub, 'source_pdf', new_rel, 'retrieval.human_submission.source_pdf')

        referenced = set(accepted)
        for rid, final in sorted(self.reqs.items()):
            last = self.doc(final).get('last_submission') or {}
            cur = last.get('source_pdf') or ''
            if cur in accepted:
                self.set(final, last, 'source_pdf', accepted[cur], 'last_submission.source_pdf')
            elif cur.startswith('human_submissions/'):
                sha = Path(cur).parent.name
                target = f'uploads/rejected/{rid}-{sha[:16]}.pdf'
                self.move(self.inbox / cur, self.desk / target, expect_sha=sha)
                referenced.add(cur)
                self.set(final, last, 'source_pdf', target, 'last_submission.source_pdf')
            elif cur.startswith('uploads/rejected/'):     # request already rewritten (cluster after pull)
                sha = (last.get('source_hash') or '').removeprefix('sha256:')
                old = f'human_submissions/{sha}/source.pdf'
                self.move(self.inbox / old, self.desk / cur, expect_sha=sha or None)
                referenced.add(old)

        root = self.inbox / 'human_submissions'
        for folder in sorted(p for p in root.glob('*') if p.is_dir() and p.name != 'chapters'):
            rel = f'human_submissions/{folder.name}/source.pdf'
            if rel not in referenced and (self.inbox / rel).exists():
                self.move(self.inbox / rel, self.uploads / 'rejected' / f'{folder.name[:16]}.pdf')
        for cut in sorted((root / 'chapters').glob('*.pdf')):
            sha = sha256(cut)
            if sha in by_sha:
                self.ops.append(('remove', cut))
                self.gone.add(cut)
                self.say(f'REMOVE {self.rel(cut)} (same sha256 as inbox/{by_sha[sha]})')
            else:
                self.say(f'LEAVE {self.rel(cut)}: no accepted human PDF has its sha256')

    # ---- step 3: drops --------------------------------------------------------------------

    def drops(self):
        for pdf in sorted((self.desk / 'upload').glob('*.pdf')):
            self.move(pdf, self.uploads / pdf.name)
        numbered = sorted((self.inbox / 'full_text_requests' / 'pdfs').glob('*.pdf'))
        if not numbered:
            return
        order = json.loads(self.desk_order.read_text())['papers']
        for pdf in numbered:
            if not NNN.fullmatch(pdf.stem) or int(pdf.stem) >= len(order):
                self.say(f'UNMAPPED {self.rel(pdf)}: not an entry number of {self.desk_order.name} (left)')
                continue
            rid = desk_layout.entry_id(order[int(pdf.stem)])
            final = self.reqs.get(rid)
            if not final:
                self.say(f'UNMAPPED {self.rel(pdf)}: {rid} has no full-text request (left)')
                continue
            target = self.uploads / f'{rid}.pdf' if final.parent.name == 'open' else self.uploads / 'done' / f'{rid}.pdf'
            self.move(pdf, target)

    # ---- step 4: runs ---------------------------------------------------------------------

    def runs(self):
        for run in sorted(p for p in (self.desk / 'runs').glob('*') if p.is_dir()):
            if run.name == 'legacy':
                self.say(f'SKIP (never migrated) {self.rel(run)}')
                continue
            numbered = sorted(run.glob('[0-9][0-9][0-9].json'))
            if not numbered and not (run / desk_layout.REPORTS).is_dir():
                self.say(f'LEAVE {self.rel(run)}: no numbered entries and no reports/')
                continue
            self.run(run, numbered)

    def run(self, run, numbered):
        reports = desk_layout.reports_dir(run)
        before = len(self.refusals)
        entries = {f.stem: entry_pid(json.loads(f.read_text())) for f in numbered}
        for nnn, pid in entries.items():
            if pid is None:
                self.refuse(f'{self.rel(run)}/{nnn}.json has no DOI or URL to name it by')
        for pid, n in Counter(entries.values()).items():
            if pid and n > 1:
                self.refuse(f'{self.rel(run)}: {n} entries map to {pid}.json')
        summary_src = next((p for p in (run / 'summary.json', reports / 'summary.json') if p.exists()), None)
        summary = json.loads(summary_src.read_text()) if summary_src else []
        ids = {f'{i:03d}': row.get('paper_id') or entry_pid(row)
               for i, row in enumerate(summary if isinstance(summary, list) else [])}
        for i, row in enumerate(summary if isinstance(summary, list) else []):
            position = entries.get(f'{i:03d}')
            if not row.get('paper_id') and position and entry_pid(row) != position:
                self.refuse(f'{self.rel(run)}: summary.json row {i} is {entry_pid(row)} but entry {i:03d}.json '
                            f'is {position}; rows are not in entry order')
        ids.update(entries)
        index_src = next((p for p in (run / 'paper_status_index.json', reports / 'paper_status_index.json')
                          if p.exists()), None)
        index = json.loads(index_src.read_text()) if index_src else {}
        # Action intake also reads the older outputs/ location; its rows count for the pending check.
        nested = run / 'outputs' / 'paper_status_index.json'
        rows = list(index.values()) + (list(json.loads(nested.read_text()).values()) if nested.exists() else [])
        old_paths = any(NNN.fullmatch(Path(str(row.get(k) or '')).stem) for row in rows
                        for k in ('record_path', 'file_path'))
        if (numbered or old_paths) and any('kb_review_pending' in row.values() for row in rows):
            self.refuse(f'{self.rel(run)}: paper_status_index.json has kb_review_pending rows '
                        '(approval plans embed entry paths); finish or clear those reviews first')
        if len(self.refusals) > before:
            return

        for f in numbered:
            target = run / f'{entries[f.stem]}.json'
            if target.exists() and sha256(target) != sha256(f):
                self.refuse(f'{self.rel(run)}: {target.name} already exists and differs from {f.name}')
                return
        for f in numbered:
            self.move(f, run / f'{entries[f.stem]}.json')
        for name in RUN_FILES:
            if (run / name).is_file():
                self.move(run / name, reports / name)

        if isinstance(summary, list) and summary_src:
            final = reports / 'summary.json'
            rows = self.doc(final)
            added = 0
            for i, row in enumerate(rows):
                if not row.get('paper_id'):
                    rows[i] = {'paper_id': ids[f'{i:03d}'], **row}
                    added += 1
            if added:
                self.dirty.add(final)
                self.say(f'REWRITE {self.rel(final)} paper_id added to {added} rows')
        for name in TASK_FILES:
            final = reports / name
            if not self.exists(final):
                continue
            text = self.texts[final] = Path(self.origin.get(final, final)).read_text()
            new, n = self.anchors(text, ids)
            left = re.findall(r'^## (\d{3}) · ', new, re.M)
            if left:
                self.say(f'WARN {self.rel(final)}: no paper ID for sections {", ".join(left)}')
            if new != text:
                self.texts[final] = new
                self.dirty.add(final)
                self.say(f'REWRITE {self.rel(final)} {n} entry numbers -> paper IDs (ticks kept)')
        if index_src:
            final = reports / 'paper_status_index.json'
            for key, row in self.doc(final).items():
                for field in ('record_path', 'file_path'):
                    value = row.get(field)
                    stem = Path(value).stem if value else ''
                    if value and value.endswith('.json') and NNN.fullmatch(stem) and ids.get(stem):
                        self.set(final, row, field, value[:-len(stem) - 5] + f'{ids[stem]}.json', f'{key} {field}')

    @staticmethod
    def anchors(text, ids):
        """Rewrite '## NNN · ' headings, Contents links and 'entry `NNN.json`' to paper IDs; ticks are untouched."""
        rules = [(r'^## (\d{3}) · ', '## {} · '), (r'^- \[(\d{3}) · ', '- [{} · '),
                 (r'\(#(\d{3})--', '(#{}--'), (r'entry `(\d{3})\.json`', 'entry `{}.json`')]
        count = 0
        for pattern, fmt in rules:
            text, n = re.subn(pattern, lambda m, fmt=fmt: fmt.format(ids.get(m.group(1)) or m.group(1)), text,
                              flags=re.M)
            count += n
        return text, count

    # ---- step 5: old folders --------------------------------------------------------------

    def old_folders(self):
        for folder in (self.inbox / 'human_submissions', self.inbox / 'full_text_requests', self.desk / 'upload'):
            if not folder.is_dir():
                continue
            left = [p for p in folder.rglob('*') if p.is_file() and p not in self.gone]
            kept = [p for p in left if p.name not in PLACEHOLDERS]
            if kept:
                self.say(f'LEAVE {self.rel(folder)}: {len(kept)} files remain, e.g. {self.rel(kept[0])}')
                continue
            for p in left:
                self.ops.append(('remove', p))
                self.say(f'REMOVE {self.rel(p)} (placeholder)')
            self.ops.append(('rmdir', folder))
            self.say(f'RMDIR {self.rel(folder)}')

    # ---- execution ------------------------------------------------------------------------

    def plan(self):
        self.requests()
        self.human_pdfs()
        self.drops()
        self.runs()
        self.old_folders()

    @staticmethod
    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + '.tmp')
        tmp.write_text(text)
        tmp.replace(path)

    def apply(self):
        for op in self.ops:
            if op[0] == 'move':
                src, dst = op[1], op[2]
                if dst.exists():
                    raise FileExistsError(dst)
                dst.parent.mkdir(parents=True, exist_ok=True)
                src.rename(dst)
            elif op[0] == 'remove':
                op[1].unlink()
            elif op[0] == 'rmdir':
                for d in sorted((p for p in op[1].rglob('*') if p.is_dir()), key=lambda p: -len(p.parts)):
                    d.rmdir()
                op[1].rmdir()
        for path in self.dirty:
            if path in self.texts:
                self.write(path, self.texts[path])
            else:
                self.write(path, json.dumps(self.docs[path], indent=2) + '\n')

    def check_planned(self):
        """Dry-run check: the planned bytes match each human PDF's hash and meta still equals its index row."""
        papers = self.docs.get(self.inbox / 'papers.json', {})
        failed = 0
        for pid in self.human_rows:
            row = papers[pid]
            meta = self.docs.get(self.inbox / row['meta']) or json.loads((self.inbox / row['meta']).read_text())
            sub = row['retrieval']['human_submission']
            target = self.inbox / sub['source_pdf']
            source = self.origin.get(target, target)
            problem = ('metadata differs from papers.json row' if any(meta.get(k) != row.get(k) for k in meta) else
                       'PDF missing' if not Path(source).exists() else
                       'PDF hash mismatch' if 'sha256:' + sha256(source) != sub['source_hash'] else None)
            failed += bool(problem)
            self.say(f'CHECK {"FAIL" if problem else "ok"} {pid}' + (f': {problem}' if problem else ''))
        return failed

    def verify(self):
        sys.path.insert(0, str(REPO / 'agents' / 'retrieval'))
        from core.preparation import _cached
        papers = json.loads((self.inbox / 'papers.json').read_text())
        failed = 0
        for pid in self.human_rows:
            try:
                _cached(self.inbox, pid, papers[pid], papers[pid]['doi'])
                self.say(f'VERIFY ok {pid}')
            except Exception as exc:
                failed += 1
                self.say(f'VERIFY FAIL {pid}: {type(exc).__name__}: {exc}')
        return failed


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--desk', type=Path, default=REPO / 'desk')
    ap.add_argument('--desk-order', type=Path, default=REPO / 'scripts' / 'hpc' / 'opkc_desk.json')
    ap.add_argument('--apply', action='store_true', help='make the changes (default: dry run)')
    args = ap.parse_args(argv)
    running = run_desk_processes()
    if running:
        print(f'REFUSE run_desk.py is running (pids {running.split()}); wait for it to finish. Nothing changed.')
        return 1
    migration = Migration(args.desk.resolve(), args.desk_order)
    migration.plan()
    if migration.refusals:
        print(f'Refused ({len(migration.refusals)} reasons above). Nothing changed.')
        return 1
    failed = migration.check_planned()
    if args.apply and failed:
        print(f'REFUSE {failed} human-PDF papers fail the planned check (CHECK FAIL above). Nothing changed.')
        return 1
    if not args.apply:
        print('Dry run: nothing changed. status.csv is regenerated and the full cache check (_cached) '
              'runs with --apply.')
        return 1 if failed else 0
    migration.apply()
    from scripts.desk_status import write_status
    print('WROTE ' + ', '.join(migration.rel(p) for p in write_status(migration.desk)))
    failed = migration.verify()
    if failed:
        print(f'FAILED: {failed} human-PDF papers fail the cache check; they would re-prepare. Fix before any run.')
        return 1
    print(f'Done: {len(migration.human_rows)} human-PDF papers pass the cache check.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
