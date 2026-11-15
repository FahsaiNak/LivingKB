"""Visual figure inspection: rendering from retained PDFs, the judging rules and access wiring."""
import json
from types import SimpleNamespace

import pymupdf
import pytest

from config import Config
from core import figures
from core.data_access import assess_access
from core.llm import OllamaLLM
from core.tools import ToolBox

CAPTION = 'Figure 2. Nasal viral load (log10 copies/mL) by day after inoculation for each of the 12 ferrets.'
PAPER_TEXT = ('# Ferrets\n\n## Results\n\nAll twelve animals shed virus.\n\n**Figure 2.** Nasal viral load '
              '(log10 copies/mL) by day after inoculation for each of the 12 ferrets.\n')
GOOD = {'figure_found': True, 'plot_type': 'values_over_time',
        'x_axis_label': 'Day after inoculation', 'x_axis_units': 'days',
        'y_axis_label': 'Nasal viral load', 'y_axis_units': 'log10 copies/mL',
        'axes_readable': 'yes', 'measured_observations': 'yes', 'individual_trajectories': 'yes',
        'digitizable': 'yes', 'approx_individual_series': 12, 'panels': 'A', 'notes': ''}


def make_pdf(path, pages_before=1):
    with pymupdf.open() as doc:
        for _ in range(pages_before):
            doc.new_page().insert_text((50, 80), 'Introduction text about ferrets and viral shedding.')
        page = doc.new_page()
        for i in range(12):   # a 'plot': one polyline per ferret
            page.draw_polyline([(80 + 40 * d, 400 - 10 * i - 15 * d) for d in range(10)], color=(0, 0, 0.8))
        page.draw_rect(pymupdf.Rect(70, 120, 480, 420))
        page.insert_textbox(pymupdf.Rect(70, 440, 520, 520), CAPTION, fontsize=9)
        doc.save(path)
    return path


def paper(tmp_path, retrieval=None):
    return {'id': 'p_fig', 'meta': {'title': 'Ferrets', 'retrieval': retrieval or {}},
            'text': PAPER_TEXT, 'sections': {'Results': PAPER_TEXT.split('## Results\n\n')[1]}}


class VisionLLM:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def complete(self, role, paper_id, system, user, schema, temperature=0.0, tier='small',
                 want_probs=False, images=None):
        self.calls.append({'role': role, 'images': images, 'user': user})
        return json.loads(json.dumps(self.answer))


def ctx_for(tmp_path, answer=GOOD, cfg=None):
    return SimpleNamespace(cfg=cfg or Config(), llm=VisionLLM(answer), papers_dir=tmp_path)


def test_renders_the_captioned_figure_from_the_retained_pdf(tmp_path):
    pdf = make_pdf(tmp_path / 'paper.pdf', pages_before=2)
    png, image = figures.render_figure(pdf, 'Figure 2', CAPTION)
    assert png.startswith(b'\x89PNG') and image['page'] == 3 and image['region'] == 'figure_crop'
    with pytest.raises(figures.FigureUnavailable, match='caption'):
        figures.render_figure(pdf, 'Figure 5')


def test_publisher_and_human_pdfs_are_found_and_hash_checked(tmp_path):
    (tmp_path / 'p_fig').mkdir()
    make_pdf(tmp_path / 'p_fig' / 'source.pdf')
    assert figures.source_pdf(paper(tmp_path), tmp_path).name == 'source.pdf'
    human = {'human_submission': {'source_pdf': 'p_fig/source.pdf', 'source_hash': 'sha256:' + '0' * 64}}
    with pytest.raises(figures.FigureUnavailable, match='hash'):
        figures.source_pdf(paper(tmp_path, human), tmp_path)
    with pytest.raises(figures.FigureUnavailable, match='XML'):
        figures.source_pdf({**paper(tmp_path), 'id': 'jats_only'}, tmp_path)


@pytest.mark.parametrize('change,status', [
    ({}, 'verified'),
    ({'individual_trajectories': 'no'}, 'rejected'),
    ({'plot_type': 'schematic'}, 'rejected'),
    ({'measured_observations': 'unclear'}, 'unclear'),
    ({'approx_individual_series': 0}, 'unclear'),
    ({'figure_found': False}, 'unclear'),
    ({'y_axis_label': 'Hemoglobin concentration', 'y_axis_units': 'g/dL'}, 'unclear'),   # not in the paper
])
def test_judge_requires_clear_grounded_answers(change, status):
    assert figures.judge({**GOOD, **change}, PAPER_TEXT)[0] == status


def run_verify(tmp_path, answer):
    (tmp_path / 'p_fig').mkdir(exist_ok=True)
    make_pdf(tmp_path / 'p_fig' / 'source.pdf')
    ctx = ctx_for(tmp_path, answer)
    box = ToolBox(paper(tmp_path), 'locator', 0, ctx=ctx)
    quote = 'Nasal viral load (log10 copies/mL) by day after inoculation for each of the 12 ferrets.'
    return box, ctx, box.call('verify_data_access', dict(section='Results', figure='Figure 2', relevance_quote=quote))


def test_visually_confirmed_figure_becomes_verified_public_access(tmp_path):
    box, ctx, call = run_verify(tmp_path, GOOD)
    result = call['result']
    assert result['status'] == 'verified' and result['method_status'] == 'visually_verified'
    assert result['verification_scope'] == 'figure_image' and result['location']['page'] == 2
    assert result['visual_inspection']['image']['image_sha256']
    assert ctx.llm.calls[0]['role'] == 'figure_inspector.inspect' and ctx.llm.calls[0]['images'][0].startswith(b'\x89PNG')
    access = assess_access({'data_exists': {'value': 'yes'}, 'access': {'value': 'public',
        'evidence': [{'tool_call_id': call['id']}]}}, box.calls,
        {call['id']: {'status': 'relevant', 'representative_call_id': call['id']}})
    assert access['status'] == 'verified' and not access['issues']


def test_failed_or_unclear_figures_never_count_as_verified(tmp_path):
    _, _, rejected = run_verify(tmp_path, {**GOOD, 'individual_trajectories': 'no'})
    assert rejected['result']['status'] == 'unverified' and 'individual trajectories: no' in rejected['result']['reason']
    _, _, unclear = run_verify(tmp_path, {**GOOD, 'axes_readable': 'unclear'})
    assert unclear['result']['status'] == 'source_verified' and unclear['result']['method_status'] == 'suggested'
    assert 'visual check: axes readable: unclear' in unclear['result']['reason']


def test_without_image_or_model_the_caption_only_result_is_unchanged(tmp_path):
    ctx = ctx_for(tmp_path)
    box = ToolBox(paper(tmp_path), 'locator', 0, ctx=ctx)   # no PDF in the inbox
    quote = 'Nasal viral load (log10 copies/mL) by day after inoculation for each of the 12 ferrets.'
    result = box.call('verify_data_access', dict(section='Results', figure='Figure 2', relevance_quote=quote))['result']
    assert result['status'] == 'source_verified' and result['visual_inspection']['status'] == 'no_image'
    assert not ctx.llm.calls
    cfg = Config()
    for tier in cfg.models.values():
        tier['figure_inspector'] = None
    box = ToolBox(paper(tmp_path), 'locator', 0, ctx=ctx_for(tmp_path, cfg=cfg))
    result = box.call('verify_data_access', dict(section='Results', figure='Figure 2', relevance_quote=quote))['result']
    assert result['visual_inspection']['reasons'] == ['no figure_inspector model configured']


def test_inspect_figure_tool_reports_and_caches(tmp_path):
    (tmp_path / 'p_fig').mkdir()
    make_pdf(tmp_path / 'p_fig' / 'source.pdf')
    ctx = ctx_for(tmp_path)
    box = ToolBox(paper(tmp_path), 'locator', 0, ctx=ctx)
    first = box.call('inspect_figure', {'section': 'Results', 'figure': 'Figure 2'})['result']
    assert first['status'] == 'verified' and first['answer']['approx_individual_series'] == 12
    box.call('verify_data_access', dict(section='Results', figure='Figure 2',
             relevance_quote='Nasal viral load (log10 copies/mL) by day after inoculation for each of the 12 ferrets.'))
    assert len(ctx.llm.calls) == 1   # the same figure is not inspected twice
    assert 'error' in ToolBox(paper(tmp_path), 'locator', 0).call('inspect_figure', {'section': 'Results', 'figure': 'Figure 2'})['result']


def test_ollama_sends_images_with_the_user_message(monkeypatch):
    seen = {}

    class Client:
        def __init__(self, **kwargs):
            pass

        def chat(self, **kwargs):
            seen.update(kwargs)
            return SimpleNamespace(message=SimpleNamespace(content='{}'), prompt_eval_count=1, eval_count=1)

    monkeypatch.setattr('ollama.Client', Client)
    OllamaLLM(Config()).complete('figure_inspector.inspect', 'p1', 's', 'u', {'type': 'object'}, images=[b'png'])
    assert seen['model'] == 'qwen3.8:latest' and seen['messages'][1]['images'] == [b'png']
