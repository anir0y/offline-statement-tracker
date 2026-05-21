from pathlib import Path

from ost.config_loader import UserConf
from ost.models import Account, UserProfile
from ost.simulation import assert_invariants, run, synthesize


def _user():
    return UserConf(
        profile=UserProfile(full_name="Sim Doe"),
        accounts=[
            Account(id="sim_hdfc", type="bank", bank="HDFC_BANK",
                    account_number="50100099999999", last4="9999"),
            Account(id="sim_icici", type="bank", bank="ICICI_BANK",
                    account_number="001234567890", last4="7890"),
            Account(id="sim_cc", type="card", bank="HDFC_CARD",
                    card_number_last4="5678"),
        ],
    )


def test_synthesize_is_deterministic_for_seed():
    a = synthesize(user=_user(), months=3, seed=7)
    b = synthesize(user=_user(), months=3, seed=7)
    assert len(a) == len(b)
    assert [t.id for t in a] == [t.id for t in b]


def test_synthesize_varies_with_seed():
    a = synthesize(user=_user(), months=3, seed=7)
    b = synthesize(user=_user(), months=3, seed=99)
    assert [t.id for t in a] != [t.id for t in b]


def test_full_simulation_invariants(tmp_path):
    cats = Path(__file__).resolve().parent.parent / "config" / "categories.yml"
    report = run(
        user=_user(),
        db_path=tmp_path / "sim.db",
        months=6,
        seed=42,
        categories_yml=cats,
    )
    failures = assert_invariants(report, months=6)
    assert not failures, failures
    # spot-checks
    assert report.transactions > 6 * 30
    assert report.credit_total > 0
    assert report.spend_total < 0
    assert report.validation_errors == 0
    assert report.dedup_flags >= 6 * 2  # at least the IMPS self-transfers should hit


def test_simulation_no_db_errors(tmp_path):
    report = run(
        user=_user(),
        db_path=tmp_path / "sim.db",
        months=2,
        seed=1,
    )
    assert report.validation_errors == 0
