"""Visual figure inspection: render a figure from the paper's retained PDF and ask a vision model.

The Locator otherwise only sees a figure's caption, which cannot show whether the plot holds
individual-level longitudinal measurements. Here the harness finds the figure in the PDF the
paper was converted from, renders it, and asks the `figure_inspector` model a fixed checklist.
A figure counts as visually verified only when every check is a clear "yes" and the reported
axis text is grounded in the paper; anything unclear stays a curator task.
"""
import hashlib
import json
import re
from pathlib import Path

from .paper import normalize

DPI = 150
MAX_SIDE = 1600          # pixels; keeps the image within the model's context
MIN_CLIP_SHARE = 0.12    # graphics region must cover this share of the page to be used as a crop

CHECKS = ('axes_readable', 'measured_observations', 'individual_trajectories', 'digitizable')
TRI = {'enum': ['yes', 'no', 'unclear']}
SCHEMA = {
    'type': 'object',
    'properties': {
        'figure_found': {'type': 'boolean'},
        'plot_type': {'enum': ['values_over_time', 'bar_or_box', 'heatmap', 'schematic', 'table_image', 'other']},
        'x_axis_label': {'type': 'string', 'maxLength': 120},
        'x_axis_units': {'type': 'string', 'maxLength': 60},
        'y_axis_label': {'type': 'string', 'maxLength': 120},
        'y_axis_units': {'type': 'string', 'maxLength': 60},
        **{k: TRI for k in CHECKS},
        'approx_individual_series': {'type': 'integer', 'minimum': 0},
        'panels': {'type': 'string', 'maxLength': 200},
        'notes': {'type': 'string', 'maxLength': 400},
    },
    'required': ['figure_found', 'plot_type', 'x_axis_label', 'x_axis_units', 'y_axis_label', 'y_axis_units',
                 *CHECKS, 'approx_individual_series', 'panels', 'notes'],
    'additionalProperties': False,
}
SYSTEM = """You inspect one scientific figure image for a pathogen-kinetics data screen.
Look only at the figure the user names (the image may show a whole page). Answer from what
is visible; never guess. Use "unclear" when the image does not let you decide.
- axes_readable: axis labels and tick values (with units) can be read.
- measured_observations: plotted points are measurements, not only fitted/model curves.
- individual_trajectories: individual participants/animals are followed over time
  (separate lines, markers or small multiples per individual), not only group summaries.
- digitizable: values could be read off the plot with a digitizer.
Copy axis labels and units exactly as printed. Count individual series approximately (0 if none)."""


class FigureUnavailable(Exception):
    """No image can be produced for this figure (no retained PDF, caption not found, ...)."""


# ---- finding the figure in the PDF ------------------------------------------------------------

def source_pdf(paper, inbox):
    """The PDF this paper's Markdown came from, if the inbox keeps it (hash-checked when recorded)."""
    inbox = Path(inbox)
    retrieval = (paper.get('meta') or {}).get('retrieval') or {}
    human = retrieval.get('human_submission') or {}
    if human.get('source_pdf'):
        path = inbox / human['source_pdf']
        if not path.exists():
            raise FigureUnavailable('submitted PDF is missing from the inbox')
        digest = 'sha256:' + hashlib.sha256(path.read_bytes()).hexdigest()
        if human.get('source_hash') and digest != human['source_hash']:
            raise FigureUnavailable('submitted PDF does not match its recorded hash')
        return path
    path = inbox / paper['id'] / 'source.pdf'
    if path.exists():
        return path
    raise FigureUnavailable(f"no retained PDF for this paper (route {retrieval.get('route') or 'unknown'}); "
                            'figure images from XML sources are not supported yet')


def _label_pattern(figure):
    m = re.search(r'(S?\d+)', figure or '')
    if not m:
        raise FigureUnavailable(f'cannot read a figure number from {figure!r}')
    num = m.group(1).replace('S', r'S\s*')
    supplementary = r'(?:Supplementary|Extended\s+Data|Appendix)\s+' if re.match(r'(?i)(supp|extended|appendix)', figure) else ''
    return re.compile(rf'^\W*{supplementary}(?:fig(?:ure)?\.?|figure)\s*{num}(?![\d])\s*[.:|)\-–—]?', re.I)


def find_caption(doc, figure, caption_hint=''):
    """(page index, caption rect) of the caption block that starts with this figure's label."""
    pattern, hint = _label_pattern(figure), normalize(caption_hint)[:60]
    best = None
    for index, page in enumerate(doc):
        for block in page.get_text('blocks'):
            x0, y0, x1, y1, text = block[:5]
            flat = ' '.join(text.split())
            if not pattern.match(flat):
                continue
            score = 1 + (3 if hint and hint[:40] in normalize(flat) else 0) + (1 if len(flat) > 80 else 0)
            if best is None or score > best[0]:
                best = (score, index, (x0, y0, x1, y1))
    if best is None:
        raise FigureUnavailable(f'caption for {figure!r} not found in the PDF')
    return best[1], best[2]


ANY_CAPTION = re.compile(r'^\W*(?:(?:Supplementary|Extended\s+Data)\s+)?(?:fig(?:ure)?\.?|table)\s*S?\d+\s*[.:|]', re.I)


def _graphics_clip(page, caption):
    """Union of image and vector-graphics boxes on the caption's page, or None if too small."""
    import pymupdf
    rects = [r for info in page.get_images(full=True) for r in page.get_image_rects(info[0])]
    rects += [d['rect'] for d in page.get_drawings() if d['rect'].width > 4 and d['rect'].height > 4]
    page_rect, caption = page.rect, pymupdf.Rect(caption)
    rects = [r & page_rect for r in rects if (r & page_rect).get_area() > 0]
    # Figures normally sit above their caption; graphics below it belong to the next figure/table.
    # ...and below any earlier caption on the same page (that region is the previous figure).
    ceiling = max((b[3] for b in page.get_text('blocks')
                   if b[3] <= caption.y0 and ANY_CAPTION.match(' '.join(b[4].split()))), default=page_rect.y0)
    above = [r for r in rects if r.y1 <= caption.y0 + 6 and r.y0 >= ceiling - 2]
    for group in (above, rects):
        if not group:
            continue
        clip = pymupdf.Rect(group[0])
        for r in group[1:]:
            clip |= r
        clip |= caption                      # keep the caption label in view
        clip = (clip + (-12, -12, 12, 12)) & page_rect
        if clip.get_area() >= MIN_CLIP_SHARE * page_rect.get_area():
            return clip
    return None


def render_figure(pdf_path, figure, caption_hint=''):
    """PNG bytes plus provenance for the named figure."""
    import pymupdf
    body = Path(pdf_path).read_bytes()
    with pymupdf.open(stream=body, filetype='pdf') as doc:
        index, caption = find_caption(doc, figure, caption_hint)
        page = doc[index]
        clip = _graphics_clip(page, caption)
        area = clip or page.rect
        zoom = min(DPI / 72, MAX_SIDE / max(area.width, area.height))
        png = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=area).tobytes('png')
    return png, {'pdf_sha256': hashlib.sha256(body).hexdigest(), 'page': index + 1,
                 'region': 'figure_crop' if clip else 'full_page',
                 'clip': [round(v, 1) for v in area], 'image_sha256': hashlib.sha256(png).hexdigest()}


# ---- asking the model and judging the answer --------------------------------------------------

_STOP = {'the', 'and', 'with', 'from', 'after', 'time', 'days', 'day', 'hours', 'hour', 'value', 'values',
         'level', 'levels', 'per', 'log', 'log10', 'axis', 'number'}


def _grounded(label, units, paper_text):
    """At least one distinctive word of the axis label or units also occurs in the paper."""
    words = {w for w in re.findall(r'[a-z][a-z0-9]{2,}', normalize(f'{label} {units}')) if w not in _STOP}
    if not words:
        return bool(normalize(label))      # e.g. 'Day' alone: generic but present
    text = normalize(paper_text)
    return any(w in text for w in words)


def judge(answer, paper_text):
    """'verified', 'rejected' or 'unclear', with the reasons."""
    reasons = []
    if not answer.get('figure_found'):
        return 'unclear', ['the requested figure was not identified in the image']
    if answer.get('plot_type') in ('schematic', 'table_image'):
        reasons.append(f"figure is a {answer['plot_type'].replace('_', ' ')}, not plotted data")
    failed = [k for k in CHECKS if answer.get(k) == 'no']
    unclear = [k for k in CHECKS if answer.get(k) == 'unclear']
    reasons += [f"{k.replace('_', ' ')}: no" for k in failed]
    if answer.get('individual_trajectories') == 'yes' and not answer.get('approx_individual_series'):
        unclear.append('approx_individual_series')
    if failed or reasons:
        return 'rejected', reasons
    if unclear:
        return 'unclear', [f"{k.replace('_', ' ')}: unclear" for k in unclear]
    ungrounded = [axis for axis in ('x', 'y') if not _grounded(
        answer.get(f'{axis}_axis_label', ''), answer.get(f'{axis}_axis_units', ''), paper_text)]
    if ungrounded:
        return 'unclear', [f"{a}-axis text reported by the model does not occur in the paper" for a in ungrounded]
    return 'verified', []


def inspect(paper, ctx, figure, caption_hint='', tier='small'):
    """Visual inspection record for one figure (cached per paper and figure on ctx)."""
    cache = ctx.__dict__.setdefault('_figure_inspections', {}) if hasattr(ctx, '__dict__') else {}
    key = (paper['id'], normalize(figure))
    if key in cache:
        return cache[key]
    model = ctx.cfg.model_for('figure_inspector', tier) if hasattr(ctx.cfg, 'model_for') else None
    try:
        if not model:
            raise FigureUnavailable('no figure_inspector model configured')
        pdf = source_pdf(paper, getattr(ctx, 'papers_dir', None) or '.')
        png, image = render_figure(pdf, figure, caption_hint)
    except FigureUnavailable as exc:
        record = {'status': 'no_image', 'reasons': [str(exc)]}
    else:
        user = (f"Paper: {paper['meta'].get('title', '')}\nFigure to inspect: {figure}\n"
                f"Caption (from the paper text): {caption_hint[:600]}")
        answer = ctx.llm.complete('figure_inspector.inspect', paper['id'], SYSTEM, user, SCHEMA,
                                  tier=tier, images=[png])
        status, reasons = judge(answer, paper['text'])
        record = {'status': status, 'reasons': reasons, 'model': model, 'answer': answer, 'image': image}
    cache[key] = record
    return record


def summary(record):
    """Short text for logs and task lists."""
    answer = record.get('answer') or {}
    axes = '; '.join(f"{a}: {answer.get(a + '_axis_label', '')} ({answer.get(a + '_axis_units', '')})"
                     for a in ('x', 'y') if answer.get(a + '_axis_label'))
    return json.dumps({'status': record['status'], 'reasons': record.get('reasons', []), 'axes': axes,
                       'individual_series': answer.get('approx_individual_series')})
