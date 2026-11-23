"""Demo settings. Models are the small local set from the design spec."""
from dataclasses import dataclass
from pathlib import Path
import sys

from dotenv import load_dotenv


# Resolve relative to this file, never the caller's working directory.
load_dotenv(Path(__file__).resolve().parents[2] / '.env', override=False)


sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from agents.common import runtime


@dataclass(init=False)
class Config:
    backend: str
    models: dict
    router_mode: str
    tiering: bool
    default_tier: str
    max_inspection_previews: int
    max_followup_previews: int
    max_source_reviews: int
    max_mapping_attempts: int
    max_replans: int
    max_react_steps: int
    defend_steps: int
    num_ctx: int
    critic_num_ctx: int
    num_predict: int
    source_context_chars: int

    def __init__(self, **overrides):
        values = runtime.load()['screening']
        unknown = overrides.keys() - values.keys()
        if unknown:
            raise TypeError(f'Unknown screening settings: {sorted(unknown)}')
        for name, value in (values | overrides).items():
            setattr(self,name,value)
        self.__post_init__()

    def __post_init__(self):
        if self.backend != 'ollama':
            raise ValueError('backend must be ollama')

    def model_for(self, role, tier):
        # figure_inspector is optional: None (or absent) disables visual figure checks.
        models = self.models.get(tier, self.models["small"])
        name = role.split(".")[0]
        return models.get(name) if name == "figure_inspector" else models[name]


# Rough parameter counts (billions) for a hardware-free cost proxy in mock runs.
MODEL_SIZE_B = {"granite4.1:3b": 3, "qwen3:4b": 4, "qwen3:8b": 8, "gemma4:12b": 12, "gpt-oss:20b": 20,
                "qwen3.8:latest": 27}
