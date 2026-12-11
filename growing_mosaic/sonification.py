"""Map measured token statistics to small, deterministic sound events."""
import math


WAVEFORMS = ("sine", "triangle", "saw", "square")


def sound_parameters(word):
    tokens = getattr(word, "tokens", ())
    if not tokens:
        return None
    probabilities = [t["probability"] for t in tokens if t.get("probability") is not None]
    uncertainties = [t["uncertainty"] for t in tokens if t.get("uncertainty") is not None]
    probability = sum(probabilities) / len(probabilities) if probabilities else None
    uncertainty = sum(uncertainties) / len(uncertainties) if uncertainties else .5
    token_id = sum((index + 1) * t["token_id"] for index, t in enumerate(tokens))
    return {"frequency": 55 * 2 ** ((token_id % 60) / 12),
            "amplitude": .04 + .1 * math.sqrt(probability if probability is not None else .25),
            "waveform": WAVEFORMS[token_id % len(WAVEFORMS)],
            "mod_rate": .15 + 5.85 * uncertainty, "mod_depth": .1 + 1.9 * uncertainty,
            "probability": probability, "uncertainty": uncertainty, "token_count": len(tokens)}
