"""Demo settings. Models are the small local set from the design spec."""
from dataclasses import dataclass, field


@dataclass
class Config:
    # tier -> role -> Ollama model tag. The Router picks the tier once per paper
    # ("model router in the harness"). The Critic is always a different family
    # from the Reader in the same tier.
    models: dict = field(default_factory=lambda: {
        "small": {
            "router": "granite4.1:3b", "planner": "granite4.1:3b", "librarian": "granite4.1:3b",
            "reader": "qwen3:4b", "locator": "qwen3:4b",
            "critic": "gemma4:12b",
        },
        "large": {
            "router": "granite4.1:3b", "planner": "granite4.1:3b", "librarian": "granite4.1:3b",
            "reader": "gemma4:12b", "locator": "qwen3:8b",
            "critic": "gpt-oss:20b",
        },
    })
    # Router: "confidence" = one call, route on the model's own token probability
    #         (cheap by default, the full loop on exception);
    #         "vote" = 3 one-shot screens, unanimous -> fast path (ablation);
    #         "off" = always the full loop (A/B baseline).
    router_mode: str = "confidence"
    router_confidence: float = 0.8   # tune on the development set
    router_samples: int = 3          # vote mode only
    router_temperature: float = 0.7  # vote mode only
    tiering: bool = True             # let the Router pick small/large models
    default_tier: str = "small"      # used when tiering is off
    max_replans: int = 2             # spec hard cap
    max_react_steps: int = 8         # ReAct tool steps per evidence agent
    defend_steps: int = 3            # tool steps an owner may take to answer the Critic
    num_ctx: int = 16384             # section-aware search keeps prompts short
    num_predict: int = 2048          # bound each structured response

    def model_for(self, role, tier):
        return self.models.get(tier, self.models["small"])[role.split(".")[0]]


# Rough parameter counts (billions) for a hardware-free cost proxy in mock runs.
MODEL_SIZE_B = {"granite4.1:3b": 3, "qwen3:4b": 4, "qwen3:8b": 8, "gemma4:12b": 12, "gpt-oss:20b": 20}
