"""Consistency checks of tbopt against the original (manuscript) implementation."""
import numpy as np
import pandas as pd
import pytest

from tbopt import config, data, model, optimize

YEARS = [2015, 2022]
AGES = config.AGE_GROUPS_40


# --- original implementation (at_b_tau12345/at_b_optimization.py, no_age/optimization.py)
def legacy_E_age(d, h, a, b):
    eta = h / d["A"]
    E = 0
    for i, age in enumerate(AGES):
        phi_t = np.exp(-eta / d["eta_tilde_" + age])
        E += sum((a * (i + 1) + b) * d["N_" + age] * phi_t)
    return E


def legacy_b(d, a):
    eta = d["h"] / d["A"]
    E0 = atNp = 0
    for i, age in enumerate(AGES):
        E0 += d["D_" + age].sum()
        atNp += sum(a * (i + 1) * d["N_" + age] * np.exp(-eta / d["eta_tilde_" + age]))
    return (E0 - atNp) / E0


def legacy_mc(E_fn, h0, pairs, dh=0.01):
    h = pd.Series(h0, dtype=float).reset_index(drop=True)
    Ei = E_fn(h)
    for i, j in pairs:
        if h[j] - dh < 0:
            continue
        h[i] += dh
        h[j] -= dh
        Ef = E_fn(h)
        if Ei <= Ef:
            h[i] -= dh
            h[j] += dh
        else:
            Ei = Ef
    return h.to_numpy(), Ei


@pytest.fixture(scope="module", params=YEARS)
def year(request):
    return request.param


@pytest.fixture(scope="module")
def df(year):
    return data.preprocess(year)


def test_filter_matches_dryad_filtered(df, year):
    f = data.load_district(year, filtered=True)
    assert len(df) == len(f)
    for col in ["N", "D", "h"]:
        assert df[col].sum() == f[col].sum()


@pytest.mark.parametrize("a", [-2.0, -0.5, 0.0, 1.0])
def test_current_configuration_reproduces_observed_deaths(df, a):
    D40 = sum(df[f"D_{t}"].sum() for t in AGES)
    assert model.age_objective(df, a)(df["h"]) == pytest.approx(D40, rel=1e-12)
    assert model.no_age_objective(df)(df["h"]) == pytest.approx(df["D"].sum(), rel=1e-12)
    assert model.b_normalized(df, a) == pytest.approx(legacy_b(df, a), rel=1e-12)


@pytest.mark.parametrize("a", [-1.3, 0.0, 0.7])
def test_objective_matches_legacy(df, a):
    rng = np.random.default_rng(1)
    h = df["h"].to_numpy(float) * rng.uniform(0.5, 1.5, len(df))
    b = legacy_b(df, a)
    assert model.age_objective(df, a)(h) == pytest.approx(legacy_E_age(df, h, a, b), rel=1e-12)


@pytest.mark.parametrize("a", [-1.3, 0.0])
def test_monte_carlo_matches_legacy(df, a):
    n = 3000
    seed = 7
    res = optimize.monte_carlo(model.age_objective(df, a), df["h"], n_steps=n, seed=seed)

    rng = np.random.default_rng(seed)  # same pair sequence as monte_carlo
    S = len(df)
    gain = rng.integers(S, size=n)
    lose = rng.integers(S - 1, size=n)
    lose += lose >= gain
    b = legacy_b(df, a)
    h_leg, E_leg = legacy_mc(lambda h: legacy_E_age(df, h, a, b), df["h"], zip(gain, lose))

    np.testing.assert_allclose(res.h, h_leg, atol=1e-9)
    assert res.E_final == pytest.approx(E_leg, rel=1e-10)
    assert res.E_final < res.E_trace[0]
    assert res.h.sum() == pytest.approx(df["h"].sum())


def test_district_population_matches_district_rows_and_province_totals():
    for y in config.YEARS:
        p, d = data.load_district_population(y), data.load_district(y)
        assert list(zip(p.sido, p.sigungu)) == list(zip(d.sido, d.sigungu))
        g = p[[f"g{a}" for a in config.AGE_GROUPS]].sum(axis=1)
        np.testing.assert_allclose(g, 1.0, atol=1e-12)
    p = data.load_district_population(2022)
    sido = data.load_sido_population_2022().drop(index="Sejong").sum(axis=1)
    assert (p.groupby("sido")["P"].sum().reindex(sido.index) == sido).all()


def test_district_deaths_layout():
    for y in config.YEARS:
        q, d = data.load_district_deaths(y), data.load_district(y)
        assert list(zip(q.sido, q.sigungu)) == list(zip(d.sido, d.sigungu))
        np.testing.assert_allclose(q[[f"q{a}" for a in config.AGE_GROUPS]].sum(axis=1), 1.0, atol=1e-12)
        f = data.load_district_deaths(y, filtered=True)
        assert list(zip(f.sido, f.sigungu)) == list(zip(*data.preprocess(y)[["sido", "sigungu"]].values.T))
        assert (f[[f"q{a}" for a in config.AGE_GROUPS_40]].to_numpy() > 0).all()  # every 40+ group has deaths


# --- district reconstruction (patients ∝ G^N, deaths ∝ G^D)
def test_restructure_identity_when_district_matches_province():
    frac = pd.DataFrame([[0.2, 0.3, 0.5], [0.2, 0.3, 0.5], [0.6, 0.4, 0.0]])
    G = pd.DataFrame([[10, 20, 30], [1, 2, 3], [5, 5, 5]], dtype=float)  # same shape within province A
    w = data.restructure_fractions(frac, G, pd.Series(["A", "A", "B"]))
    np.testing.assert_allclose(w.to_numpy(), frac.to_numpy())


def test_district_recon_keeps_totals_and_districts(monkeypatch, year):
    base = data.preprocess(year)
    monkeypatch.setattr(config, "RECON", "district")
    new = data.preprocess(year)
    assert list(zip(new.sido, new.sigungu)) == list(zip(base.sido, base.sigungu))
    all_ages = config.AGE_GROUPS
    raw = data.apply_district_structure(data.load_district(year), year)
    for p in ("n", "d"):
        s = raw[[f"{p}{a}" for a in all_ages]].sum(axis=1).dropna()
        np.testing.assert_allclose(s, 1.0)  # so N_s, D_s are preserved
    # phi age shape now differs between districts of the same province
    ratio = new[[f"phi_{a}" for a in AGES]].div(new["D"] / new["N"], axis=0)
    assert ratio.groupby(new["sido"]).std().max().max() > 1e-6
