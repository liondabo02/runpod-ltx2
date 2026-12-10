"""Daemon live tests"""
from ahos.daemon import tick_once

def test_tick_has_initiative_key(tmp_path):
    """test 1: daemon tick sonrası state.infra içinde 'initiative' anahtarı var"""
    runtime = tmp_path / "runtime"
    departments = [{'department_id': 'oyun'}, {'department_id': 'software'}]
    state = tick_once(runtime, departments)
    assert 'initiative' in state, f"Expected 'initiative' in state.infra, got {state.keys()}"
    assert 'outcome' in state, f"Expected 'outcome' in state.infra, got {state.keys()}"

def test_outcome_scope_valid(tmp_path):
    """test 2: state.infra['outcome']['scope'] in {'narrow','wide','keep'}"""
    runtime = tmp_path / "runtime"
    departments = [{'department_id': 'oyun'}, {'department_id': 'software'}]
    state = tick_once(runtime, departments)
    scope = state.get('outcome', {}).get('scope')
    assert scope in {'narrow', 'wide', 'keep'}, f"Expected scope in {{narrow, wide, keep}}, got {scope}"
