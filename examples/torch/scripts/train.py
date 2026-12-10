import random

import torch
from torch import nn

torch.manual_seed(0)
random.seed(0)
xs = torch.linspace(-3, 3, 40).unsqueeze(1)
ys = 2 * xs + 1 + 0.1 * torch.randn(40, 1)

model = nn.Linear(1, 1)
opt = torch.optim.Adam(model.parameters(), lr=0.05)
loss_fn = nn.MSELoss()
for _ in range(200):
    opt.zero_grad()
    loss = loss_fn(model(xs), ys)
    loss.backward()
    opt.step()

torch.save(model.state_dict(), snakemake.output["model"])
open(snakemake.output["loss"], "w").write(f"final loss: {loss.item():.6f}\n")
