# Training for under ₹300
**Measured, 2026-12-24 (20:44 UTC):** RTX 4090, Washington, US: **0.893 s per step** (one test of 100 steps). A box in South Korea: 0.986 s. Spent before this run: ₹40.9 (Vast's own
charges, 6 boxes, at ₹84 per dollar). The program chose **2 x 9,500 steps**, about 5.5 h, within the approved ₹250 for everything (user, 2026-12-24).

The rest of this page is the older ESTIMATE from before the measurement.

**What we have:** credit $4.31, about ₹360 (user, 2026-12-24). ₹60 stay spare, so ₹300 in total. An RTX 4090 cost about ₹44/h (median price of
2026-12-13; the live price is asked again). That is at most **6.8 hours** of box time for everything.

**What costs no money:** recording the demos and making the pictures. Both run on this laptop.

**Live price, 2026-12-24 (search only, nothing rented):** the cheapest suitable RTX 4090 boxes cost $0.38 to $0.42 per hour with 60 GB of disk, about ₹32 to
₹35 (at ₹84 per dollar). Traffic comes on top: ₹3 to ₹20 per rental, very different from box to box. The table below still uses ₹44, so it is on the safe side.

## Where the hours go
| Part | Hours | ₹ at 44/h |
|---|---|---|
| Upload, install, convert the data (ASSUMED) | 0.6 | 26 |
| Speed test: 100 steps | 0.1 | 4 |
| Saving and packing, per model | 0.15 | 7 |
| **Left for training** | **about 5.9** (one model) or **5.8** (two) | **about 260** |

The time per training step is not known. LeRobot's own figure (20,000 steps in 4 h on an A100) is 0.72 s. We have three pictures per step instead of one or two,
and a 4090. So I count with 0.7 to 1.1 s (ASSUMED).

| Choice | Steps per model | ₹ in total at 0.7 s | ₹ in total at 1.1 s | What we lose |
|---|---|---|---|---|
| A: one model (camera + sonar) | 12,000 | 145 | 207 | No camera-only model: the exam bar "sonar adds 20 points" cannot be judged |
| **B: both models, short (proposal)** | **8,000** | **188** | **270** | Less training than gurdy4's 12,000 steps, and no money for a retry |
| C: both models, longer | 12,000 | 260 | 383 (too much) | Fits only if a step takes 0.83 s or less |

**Proposal:** the speed test prints `steps_that_fit` for one and for two models. Take B, with as many steps as fit for two models, at most 12,000 each.
If fewer than 6,000 fit, take A and say openly that the sonar's benefit was not tested.

**Risks of the small run**
- gurdy4 needed 12,000 steps for one short grasp. We have three skills. 8,000 steps may be too few, and then section 6 of `docs/plan.md` applies (weak VLA).
- One failed run uses up the money. So everything that can fail is tested for free first: the data, the conversion and the program's start (`check_vla_image.py`).
- Nobody can add a retry later without new credit. The scripted baseline does not depend on this money.

**The user's OKs:** (1) Speed test: yes, at most ₹45, once the demos are recorded and checked (2026-12-24). (2) Full training: yes, at most ₹250 for everything spent on Vast (2026-12-24).
