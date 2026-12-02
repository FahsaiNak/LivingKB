"""Validated user settings shared by retrieval, screening and action."""
import copy
from functools import lru_cache
import json
import os
from pathlib import Path

from jsonschema import Draft202012Validator

REPO = Path(__file__).resolve().parents[2]
DEFAULT = REPO / 'config.json'
SCHEMA = REPO / 'agents/schemas/workflow_config.schema.json'


def config_path(path=None):
    return Path(path or os.environ.get('LIVINGKB_CONFIG') or DEFAULT).expanduser().resolve()


def _merge(base, overrides):
    result = copy.deepcopy(base)
    for key, value in overrides.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


@lru_cache(maxsize=16)
def _load(default, selected, schema, stamps):
    try:
        data = json.loads(Path(default).read_text())
        if selected != default:
            overrides = json.loads(Path(selected).read_text())
            if not isinstance(overrides, dict):
                raise ValueError('configuration must be an object')
            data = _merge(data, overrides)
        contract = json.loads(Path(schema).read_text())
    except (OSError, ValueError) as exc:
        raise ValueError(f'Cannot load workflow configuration: {exc}') from exc
    errors = sorted(Draft202012Validator(contract).iter_errors(data), key=lambda e:str(e.path))
    if errors:
        error = errors[0]
        location = '.'.join(map(str,error.path)) or 'root'
        raise ValueError(f'Invalid workflow configuration at {location}: {error.message}')
    name = data['execution']['run_name']
    if name is not None and not name.strip():
        raise ValueError('Invalid workflow configuration: run_name must not be blank')
    # Human-feedback memory is optional in the schema; default it off with no store so
    # agents can always read config['memory'] without a KeyError.
    data.setdefault('memory', {'enabled': False, 'path': None})
    return data


def load(path=None):
    selected = config_path(path)
    try:
        stamps = tuple(p.stat().st_mtime_ns for p in (DEFAULT,selected,SCHEMA))
    except OSError as exc:
        raise ValueError(f'Cannot load workflow configuration: {exc}') from exc
    return copy.deepcopy(_load(str(DEFAULT),str(selected),str(SCHEMA),stamps))


def ollama_host():
    return os.environ.get('OLLAMA_HOST') or load()['ollama']['host']


def resolve_path(value):
    path = Path(value).expanduser()
    return path if path.is_absolute() else REPO/path
