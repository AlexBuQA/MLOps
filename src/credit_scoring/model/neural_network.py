"""Архитектура NN и обертка нормализации для единого raw-features ONNX-контракта."""

from pathlib import Path
from typing import Any

import torch
from torch import nn


class CreditScoringNN(nn.Module):
    def __init__(self, n_features: int, hidden_layers: list[int], dropout: float = 0.1):
        super().__init__()
        layers: list[nn.Module] = []
        input_size = n_features
        for hidden_size in hidden_layers:
            layers.extend([nn.Linear(input_size, hidden_size), nn.ReLU(), nn.Dropout(dropout)])
            input_size = hidden_size
        layers.append(nn.Linear(input_size, 1))
        self.network = nn.Sequential(*layers)

    def forward(self, features: torch.Tensor) -> torch.Tensor:
        return self.network(features).squeeze(-1)


class NormalizedCreditNN(nn.Module):
    """Скейлер включен в граф ONNX, поэтому сервис получает необработанные признаки."""

    def __init__(self, model: CreditScoringNN, mean: torch.Tensor, scale: torch.Tensor):
        super().__init__()
        self.model = model
        self.register_buffer("mean", mean.float())
        self.register_buffer("scale", scale.float())

    def forward(self, raw_features: torch.Tensor) -> torch.Tensor:
        return self.model((raw_features - self.mean) / self.scale)


def load_checkpoint(path: str | Path, device: str = "cpu") -> dict[str, Any]:
    return torch.load(path, map_location=device, weights_only=True)


def build_from_checkpoint(
    checkpoint: dict[str, Any], normalized: bool = False
) -> tuple[nn.Module, torch.Tensor, torch.Tensor]:
    model = CreditScoringNN(
        n_features=len(checkpoint["feature_names"]),
        hidden_layers=list(checkpoint["hidden_layers"]),
        dropout=float(checkpoint["dropout"]),
    )
    model.load_state_dict(checkpoint["state_dict"])
    model.eval()
    mean = checkpoint["scaler_mean"].float()
    scale = checkpoint["scaler_scale"].float()
    if normalized:
        return NormalizedCreditNN(model, mean, scale).eval(), mean, scale
    return model, mean, scale
