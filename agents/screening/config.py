"""Demo settings. Models are the small local set from the design spec."""
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


# Resolve relative to this file, never the caller's working directory.
load_dotenv(Path(__file__).resolve().parents[2] / '.env', override=False)


@dataclass
class Config:
    backend: str = 'ollama'          # hybrid sends Reader to NVIDIA
    nvidia_max_tokens: int = 8192    # includes reasoning; separate from local num_predict
    glm_reasoning_effort: str = 'low'  # bound hosted Reader latency; high/max are optional
    # tier -> role -> model tag. The Router picks the tier once per paper
    # ("model router in the harness"). The Critic is always a different family
    # from the Reader in the same tier.
    models: dict = field(default_factory=lambda: {
        "small": {
            "router": "qwen3:8b", "planner": "qwen3:14b", "librarian": "qwen3:8b",
            "reader": "qwen3:14b", "locator": "qwen3:8b",
            "critic": "gpt-oss:20b", "figure_inspector": "qwen3.8:latest",
        },
        "large": {
            "router": "qwen3:8b", "planner": "qwen3:14b", "librarian": "qwen3:8b",
            "reader": "qwen3.6:27b", "locator": "qwen3:14b",
            "critic": "gpt-oss:20b", "figure_inspector": "qwen3.8:latest",
        },
    })
    # "tier" selects resources only; "off" uses default_tier. Both run the full loop.
    router_mode: str = "tier"
    tiering: bool = True             # let the Router pick small/large models
    default_tier: str = "small"      # used when tiering is off
    max_inspection_previews: int = 6
    max_followup_previews: int = 4
    max_source_reviews: int = 12
    max_mapping_attempts: int = 2
    max_replans: int = 2             # spec hard cap
    max_react_steps: int = 8         # ReAct tool steps per evidence agent
    defend_steps: int = 3            # tool steps an owner may take to answer the Critic
    num_ctx: int = 16384             # section-aware search keeps prompts short
    critic_num_ctx: int = 65536      # Critic receives the full paper plus evidence
    num_predict: int = 2048          # bound each structured response

    def __post_init__(self):
        if self.backend not in {'ollama', 'hybrid'}:
            raise ValueError('backend must be ollama or hybrid')
        if self.backend == 'hybrid':
            self.models = {tier:{**roles, 'reader':'z-ai/glm-5.3-flash',
                                'critic':'gpt-oss:20b'}
                           for tier, roles in self.models.items()}

    def model_for(self, role, tier):
        # figure_inspector is optional: None (or absent) disables visual figure checks.
        models = self.models.get(tier, self.models["small"])
        name = role.split(".")[0]
        return models.get(name) if name == "figure_inspector" else models[name]


# Rough parameter counts (billions) for a hardware-free cost proxy in mock runs.
MODEL_SIZE_B = {"granite4.1:3b": 3, "qwen3:4b": 4, "qwen3:8b": 8, "gemma4:12b": 12, "gpt-oss:20b": 20,
                "qwen3.8:latest": 27, "z-ai/glm-5.3-flash": 320, "deepseek-ai/deepseek-v4.1-flash": 552}
