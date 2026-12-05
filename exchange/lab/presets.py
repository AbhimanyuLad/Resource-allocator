"""Default parameters and presets for the synthetic order generator."""

DEFAULT_RESOURCES = [
    {"name": "RICE", "base_price": 100.0},
    {"name": "STEEL", "base_price": 80.0},
    {"name": "COPPER", "base_price": 120.0},
]

DEFAULT_PARAMS = {
    "orders": 150000,
    "duration_seconds": 300,
    "start": None,
    "seed": 7,
    "resources": DEFAULT_RESOURCES,
    "arrival": "bursty",
    "volatility_bps": 6.0,
    "buy_bias": 0.50,
    "participant_mix": {
        "market_maker": 0.55,
        "retail": 0.35,
        "institution": 0.10,
    },
    "size_median": 18.0,
    "size_sigma": 0.9,
    "aggressive_ratio": 0.35,
    "tick_size": 0.05,
    "round_number_bias": 0.18,
    "correlation": 0.35,
}

PRESETS = {
    "balanced": {
        "label": "Balanced market",
        "description": "Steady two-sided flow with a healthy mix of participants.",
        "params": {
            **DEFAULT_PARAMS,
            "arrival": "poisson",
            "volatility_bps": 6.0,
            "aggressive_ratio": 0.35,
            "participant_mix": {
                "market_maker": 0.55,
                "retail": 0.35,
                "institution": 0.10,
            },
        },
    },
    "volatile_open": {
        "label": "Volatile open",
        "description": "A busy open with higher volatility and more aggressive flow.",
        "params": {
            **DEFAULT_PARAMS,
            "arrival": "bursty",
            "volatility_bps": 18.0,
            "aggressive_ratio": 0.52,
            "buy_bias": 0.53,
            "round_number_bias": 0.22,
            "participant_mix": {
                "market_maker": 0.40,
                "retail": 0.35,
                "institution": 0.25,
            },
        },
    },
    "illiquid": {
        "label": "Illiquid book",
        "description": "Fewer market makers, wider passive quotes, thinner fills.",
        "params": {
            **DEFAULT_PARAMS,
            "arrival": "u_shape",
            "volatility_bps": 11.0,
            "aggressive_ratio": 0.24,
            "size_median": 26.0,
            "participant_mix": {
                "market_maker": 0.25,
                "retail": 0.45,
                "institution": 0.30,
            },
        },
    },
    "bursty_event": {
        "label": "Bursty event",
        "description": "Clustered news bursts, directional shocks, and volatility regimes.",
        "params": {
            **DEFAULT_PARAMS,
            "arrival": "bursty",
            "volatility_bps": 14.0,
            "aggressive_ratio": 0.46,
            "size_median": 22.0,
            "round_number_bias": 0.26,
            "participant_mix": {
                "market_maker": 0.45,
                "retail": 0.35,
                "institution": 0.20,
            },
        },
    },
}

PRESET_ORDER = ["balanced", "volatile_open", "illiquid", "bursty_event"]


def presets_for_ui() -> list[dict]:
    return [
        {
            "id": key,
            "label": PRESETS[key]["label"],
            "description": PRESETS[key]["description"],
            "params": PRESETS[key]["params"],
        }
        for key in PRESET_ORDER
    ]
