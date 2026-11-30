"""
model_tcn.py -- Stage 2: TCN architecture for 14-way attack-subtype
classification (dilated causal residual blocks, per Bai et al. 2018).

Moved into common/ (from ids_gbt_tcn/, the training-side directory) because
this class is now a SHARED runtime dependency: both vehicle/ids_inference.py
(loads a trained state_dict for local inference) and fl_server/server.py
(BUILD_PLAN.md Decision D1 item 2 — constructs a TCNClassifier to source
initial FL parameters) need the identical architecture definition. Content
is unchanged from ids_gbt_tcn/model_tcn.py, the module gbt-tcn_v1.ipynb's
own embedded copy (cell 14) matches — this is the exact architecture the
shipped stage2_tcn_*.pt state_dict was trained with; changing it here would
break loading that checkpoint.

Causal (not centered) convolutions, chosen for consistency with the
eventual real-time per-vehicle streaming-IDS deployment target
(CLAUDE.md's decentralized architecture), even though training/evaluation
here is offline/batch. Flagged as a deliberate, revisitable choice, not an
accident.

Known gotcha (BUILD_PLAN.md Part D, Decision D1 item 1): `weight_norm`
stores `parametrizations.weight.original0`/`original1` entries in
`state_dict()` rather than a plain `weight` key. Any code that captures a
fixed, explicitly-ordered list of state_dict keys for FL parameter exchange
must account for this.
"""
from __future__ import annotations
import torch
import torch.nn as nn


class Chomp1d(nn.Module):
    """Removes the extra right-side padding causal conv introduces, so
    output length matches input length."""
    def __init__(self, chomp_size: int):
        super().__init__()
        self.chomp_size = chomp_size

    def forward(self, x):
        return x[:, :, :-self.chomp_size] if self.chomp_size > 0 else x


class TemporalBlock(nn.Module):
    def __init__(self, n_in: int, n_out: int, kernel_size: int, dilation: int, dropout: float = 0.25):
        super().__init__()
        padding = (kernel_size - 1) * dilation
        self.conv1 = nn.utils.parametrizations.weight_norm(
            nn.Conv1d(n_in, n_out, kernel_size, padding=padding, dilation=dilation)
        )
        self.chomp1 = Chomp1d(padding)
        self.relu1 = nn.ReLU()
        self.drop1 = nn.Dropout(dropout)

        self.conv2 = nn.utils.parametrizations.weight_norm(
            nn.Conv1d(n_out, n_out, kernel_size, padding=padding, dilation=dilation)
        )
        self.chomp2 = Chomp1d(padding)
        self.relu2 = nn.ReLU()
        self.drop2 = nn.Dropout(dropout)

        self.downsample = nn.Conv1d(n_in, n_out, 1) if n_in != n_out else None
        self.relu_out = nn.ReLU()

    def forward(self, x):
        out = self.drop1(self.relu1(self.chomp1(self.conv1(x))))
        out = self.drop2(self.relu2(self.chomp2(self.conv2(out))))
        res = x if self.downsample is None else self.downsample(x)
        return self.relu_out(out + res)


class TCNClassifier(nn.Module):
    def __init__(self, n_numeric_features: int, n_classes: int,
                 cat_cardinalities: list, cat_embed_dim: int = 6,
                 channels: int = 64, n_blocks: int = 5, kernel_size: int = 3,
                 dropout: float = 0.25, head_hidden: int = 96):
        super().__init__()
        self.embeddings = nn.ModuleList([
            nn.Embedding(card + 1, cat_embed_dim) for card in cat_cardinalities  # +1 for the UNKNOWN code
        ])
        n_in = n_numeric_features + cat_embed_dim * len(cat_cardinalities)

        blocks = []
        prev_c = n_in
        for i in range(n_blocks):
            dilation = 2 ** i
            blocks.append(TemporalBlock(prev_c, channels, kernel_size, dilation, dropout))
            prev_c = channels
        self.tcn = nn.Sequential(*blocks)

        self.head = nn.Sequential(
            nn.Linear(channels * 2, head_hidden),  # avg-pool + max-pool concatenated
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(head_hidden, n_classes),
        )

    def forward(self, x_numeric, x_categorical):
        # x_numeric: (B, T, N_num), x_categorical: (B, T, N_cat)
        embeds = [emb(x_categorical[:, :, i]) for i, emb in enumerate(self.embeddings)]
        x = torch.cat([x_numeric] + embeds, dim=-1)  # (B, T, C)
        x = x.transpose(1, 2)  # (B, C, T) for conv1d
        x = self.tcn(x)  # (B, channels, T)
        avg_pool = x.mean(dim=2)
        max_pool = x.max(dim=2).values
        pooled = torch.cat([avg_pool, max_pool], dim=1)
        return self.head(pooled)
