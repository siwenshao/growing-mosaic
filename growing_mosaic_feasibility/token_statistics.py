"""Observe actual GPT-2 sampling with bounded, scalar-only statistics."""
import math


class TokenStatistics:
    def __init__(self, torch, prompt_ids, temperature, top_k):
        from transformers import TemperatureLogitsWarper, TopKLogitsWarper
        self.torch = torch
        self.prompt_ids = prompt_ids
        self.warpers = [TemperatureLogitsWarper(temperature), TopKLogitsWarper(top_k)]
        self.prompt = [{"token_id": prompt_ids[0], "probability": None,
                        "entropy": None, "uncertainty": None, "provided": True}]
        self.generated = []
        self.pending = None

    def summary(self, probabilities, token_id, provided=False):
        active = probabilities[probabilities > 0]
        entropy = float(-(active * active.log()).sum())
        uncertainty = entropy / math.log(len(active)) if len(active) > 1 else 0.0
        return {"token_id": int(token_id), "probability": float(probabilities[token_id]),
                "entropy": entropy, "uncertainty": min(1.0, max(0.0, uncertainty)),
                "provided": provided}

    def observe_prompt(self, module, arguments, output):
        if len(self.prompt) != 1 or output.logits.shape[1] < len(self.prompt_ids):
            return
        # These logits already belong to generation's first forward pass. They
        # score provided prompt tokens under the base (unwarped) distribution.
        for index, token_id in enumerate(self.prompt_ids[1:]):
            probabilities = output.logits[0, index].float().softmax(-1)
            self.prompt.append(self.summary(probabilities, token_id, provided=True))

    def __call__(self, input_ids, scores):
        if self.pending is not None:
            self.generated.append(self.summary(self.pending, int(input_ids[0, -1])))
        adjusted = scores.float().clone()
        for warper in self.warpers:
            adjusted = warper(input_ids, adjusted)
        self.pending = adjusted[0].softmax(-1)
        # Built-in temperature/top-k processors still run normally afterward.
        return scores

    def finish(self, tokens):
        if tokens and self.pending is not None:
            self.generated.append(self.summary(self.pending, tokens[-1]))
        self.pending = None
        return self.prompt + self.generated
