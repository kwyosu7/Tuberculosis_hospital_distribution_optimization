"""Compare the province (results/) and district (results/recon_district/) age reconstructions.

Run after: TB_RECON=district TB_RESULT_DIR=results/recon_district python scripts/run_pipeline.py
Prints summary tables and writes figures/recon_compare/recon_compare.pdf (internal check only).
"""
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.backends.backend_pdf import PdfPages
from scipy.stats import spearmanr

from tbopt import analysis, config, data, optimize

DIRS = {"old": config.ROOT / "results", "new": config.ROOT / "results" / "recon_district"}
LABEL = {"old": "province fractions (current)", "new": "district G^N / G^D (new)"}
COLOR = {"old": "#d9822b", "new": "#2a6fdb"}  # validated pair (dataviz validator, light)
A = config.AGE_GROUPS_40
YEARS = list(config.YEARS)
OUT = config.FIG_DIR / "recon_compare" / "recon_compare.pdf"


def use(k):
    config.RESULT_DIR = DIRS[k]


def load(k, y):
    use(k)
    return dict(df=data.load_processed(y), dh=analysis.hospital_change_age_vs_noage(y).to_numpy(),
                h0=optimize.load_result("age", y, config.A_ZERO_INDEX)["h"])


summ = {}
for k in DIRS:
    use(k)
    summ[k] = analysis.reduction_summary()
R = {y: {k: load(k, y) for k in DIRS} for y in YEARS}

rows, phi_ratio = [], {}
for y in YEARS:
    o, n = R[y]["old"], R[y]["new"]
    assert (o["df"].sigungu.values == n["df"].sigungu.values).all()
    r = n["df"][[f"phi_{a}" for a in A]].to_numpy() / o["df"][[f"phi_{a}" for a in A]].to_numpy()
    phi_ratio[y] = r
    rows.append(dict(year=y, S=len(n["df"]), phi_ratio_p5=np.percentile(r, 5), phi_ratio_med=np.median(r),
                     phi_ratio_p95=np.percentile(r, 95), dh_spearman=spearmanr(o["dh"], n["dh"])[0],
                     dh_sign_agree=np.mean(np.sign(o["dh"]) == np.sign(n["dh"])),
                     hopt_a0_spearman=spearmanr(o["h0"], n["h0"])[0],
                     top10_overlap=len(set(np.argsort(-o["dh"])[:10]) & set(np.argsort(-n["dh"])[:10]))))
stats = pd.DataFrame(rows).set_index("year")

pd.set_option("display.width", 250, "display.precision", 3, "display.max_columns", 30)
print(pd.concat(summ, axis=1)[[(k, c) for c in ["D_40", "a_min", "reduction_a0", "reduction_amin"] for k in DIRS]])
print(stats)


# --------------------------------------------------------------------------- figures
def tidy(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(alpha=0.25, lw=0.6)


def page_phi(pdf, y=2022):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2))
    a1.boxplot(phi_ratio[y], tick_labels=config.AGE_LABELS_40, whis=(5, 95), showfliers=False,
               medianprops=dict(color=COLOR["new"], lw=2))
    a1.axhline(1, color="0.4", lw=0.8, ls="--")
    a1.set(title=f"(a) {y}: φ_new / φ_old per district (box 25–75%, whiskers 5–95%)", xlabel="age", ylabel="ratio")
    for q, ls in ((5, ":"), (50, "-"), (95, ":")):
        v = [np.percentile(phi_ratio[t], q) for t in YEARS]
        a2.plot(YEARS, v, ls, color=COLOR["new"], lw=2, marker="o", ms=4)
        a2.annotate(f"{q}th pct", (YEARS[-1], v[-1]), xytext=(6, 0), textcoords="offset points", va="center")
    a2.axhline(1, color="0.4", lw=0.8, ls="--")
    a2.set(title="(b) φ_new / φ_old over years (all districts, ages 40+)", xlabel="year", ylabel="ratio",
           xlim=(YEARS[0] - 0.3, YEARS[-1] + 1.3))
    for ax in (a1, a2):
        tidy(ax)
    fig.tight_layout()
    pdf.savefig(fig)
    plt.close(fig)


def page_shape(pdf, y=2022):
    """φ_{s,t}/φ_s for all districts of the two provinces with most analysed districts."""
    df = R[y]["old"]["df"]
    provs = df["sido"].value_counts().index[:2]
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.5), sharey="row")
    t = np.arange(len(A))
    for i, p in enumerate(provs):
        for j, k in enumerate(DIRS):
            d = R[y][k]["df"]
            d = d[d["sido"] == p]
            shape = d[[f"phi_{a}" for a in A]].to_numpy() / (d["D"] / d["N"]).to_numpy()[:, None]
            ax = axes[i, j]
            ax.plot(t, shape.T, color=COLOR[k], lw=1, alpha=0.6)
            ax.set_yscale("log")
            ax.set_xticks(t, config.AGE_LABELS_40)
            ax.set_title(f"{p}, {y} — {LABEL[k]} ({len(d)} districts)", fontsize=10)
            ax.set_ylabel("φ_{s,t} / φ_s")
            tidy(ax)
    fig.suptitle("Age shape of fatality rate within a province: current method gives one shared curve", fontsize=11)
    fig.tight_layout()
    pdf.savefig(fig)
    plt.close(fig)


def page_summary(pdf):
    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    for ax, col, title in zip(axes, ["reduction_a0", "reduction_amin", "a_min"],
                              ["(a) fatality reduction, a = 0", "(b) fatality reduction, a = a_min", "(c) a_min"]):
        for k, ls in (("old", "-"), ("new", "--")):
            v = summ[k][col] * (100 if col != "a_min" else 1)
            ax.plot(YEARS, v, ls, color=COLOR[k], lw=2, marker="o" if k == "old" else "s", ms=5, label=LABEL[k])
        ax.set(title=title, xlabel="year", ylabel="%" if col != "a_min" else "a")
        tidy(ax)
    axes[0].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    pdf.savefig(fig)
    plt.close(fig)


def page_dh(pdf, y=2022):
    o, n = R[y]["old"], R[y]["new"]
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2))
    for ax, key, title, scale in ((axes[0], "dh", f"(a) {y}: Δη (age − no-age) / η per district", 1),
                                  (axes[1], "h0", f"(b) {y}: optimal hospitals, a = 0", 1)):
        x, yy = o[key] * scale, n[key] * scale
        ax.scatter(x, yy, s=14, color=COLOR["new"], alpha=0.7, edgecolor="white", lw=0.5)
        lim = [min(x.min(), yy.min()), max(x.max(), yy.max())]
        ax.plot(lim, lim, color="0.4", lw=0.8, ls="--")
        ax.set(title=title, xlabel="current method", ylabel="new method")
        ax.text(0.03, 0.95, f"Spearman {spearmanr(x, yy)[0]:.3f}", transform=ax.transAxes, va="top")
        tidy(ax)
    ax = axes[2]
    ax.plot(YEARS, stats["dh_spearman"], "-o", color=COLOR["new"], lw=2, ms=4, label="Spearman of Δη")
    ax.plot(YEARS, stats["dh_sign_agree"], "--s", color=COLOR["old"], lw=2, ms=4, label="sign agreement of Δη")
    ax.set(title="(c) agreement of Δη between methods", xlabel="year", ylim=(0.5, 1.02))
    ax.legend(frameon=False, fontsize=8)
    tidy(ax)
    fig.tight_layout()
    pdf.savefig(fig)
    plt.close(fig)


def page_tables(pdf):
    s = pd.concat(summ, axis=1)
    tab = pd.DataFrame({
        "a_min old/new": [f"{a:.1f} / {b:.1f}" for a, b in zip(s[("old", "a_min")], s[("new", "a_min")])],
        "red. a=0 old/new (%)": [f"{100*a:.1f} / {100*b:.1f}" for a, b in zip(s[("old", "reduction_a0")], s[("new", "reduction_a0")])],
        "red. a_min old/new (%)": [f"{100*a:.1f} / {100*b:.1f}" for a, b in zip(s[("old", "reduction_amin")], s[("new", "reduction_amin")])],
        "φ ratio 5–50–95%": [f"{a:.2f}–{b:.2f}–{c:.2f}" for a, b, c in stats[["phi_ratio_p5", "phi_ratio_med", "phi_ratio_p95"]].to_numpy()],
        "Δη Spearman": stats["dh_spearman"].map("{:.2f}".format),
        "Δη sign agree": stats["dh_sign_agree"].map("{:.0%}".format),
        "top-10 overlap": stats["top10_overlap"],
        "h_opt Spearman": stats["hopt_a0_spearman"].map("{:.3f}".format),
    }, index=YEARS)
    fig, ax = plt.subplots(figsize=(13, 4))
    ax.axis("off")
    t = ax.table(cellText=tab.to_numpy(), colLabels=tab.columns, rowLabels=tab.index, loc="center", cellLoc="center")
    t.auto_set_font_size(False)
    t.set_fontsize(8.5)
    t.scale(1, 1.4)
    ax.set_title("Summary: current (province fractions) vs new (district G^N / G^D) reconstruction", fontsize=11)
    fig.tight_layout()
    pdf.savefig(fig)
    plt.close(fig)


OUT.parent.mkdir(parents=True, exist_ok=True)
with PdfPages(OUT) as pdf:
    page_tables(pdf)
    page_phi(pdf)
    page_shape(pdf)
    page_summary(pdf)
    page_dh(pdf)
print("wrote", OUT)
