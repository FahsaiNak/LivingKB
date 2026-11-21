"""The Router chooses resources; evidence agents make every screening decision."""
from types import SimpleNamespace

import jsonschema
import pytest

from config import Config
from core import steps
from core.schema import ROUTER_SCHEMA


@pytest.mark.parametrize('tier', ['small', 'large'])
def test_router_only_selects_tier_and_always_plans(tier):
    class LLM:
        calls = 0

        def complete(self, role, paper_id, system, user, schema, **kwargs):
            self.calls += 1
            assert set(schema['properties']) == {'tier', 'tier_reason'}
            assert not kwargs.get('want_probs')
            return {'tier': tier, 'tier_reason': 'Study complexity.'}

    llm = LLM()
    state = steps.init_state('p2')
    update = steps.router(state, SimpleNamespace(cfg=Config(), llm=llm))
    state.update(update)
    assert llm.calls == 1
    assert state['tier'] == tier
    assert state['route'] == 'full'
    assert state['router_mode'] == 'tier'
    assert state['router_labels'] == [] and state['router_confidence'] is None
    assert state['facts'] == {} and state['necessary'] == {}


def test_router_schema_rejects_screening_facts():
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({'tier': 'small', 'tier_reason': 'Simple study.',
                             'facts': {'in_domain': {'value': 'no'}}}, ROUTER_SCHEMA)


def test_fixed_tier_skips_router_model():
    state = steps.init_state('p1')
    state.update(steps.router(state, SimpleNamespace(
        cfg=Config(tiering=False, default_tier='large'))))
    assert state['tier'] == 'large'
    assert state['route'] == 'full'


@pytest.mark.parametrize('mode', ['confidence', 'vote'])
def test_removed_shortcut_modes_fail_explicitly(mode):
    with pytest.raises(ValueError, match="router_mode"):
        steps.router(steps.init_state('p1'), SimpleNamespace(cfg=Config(router_mode=mode)))
