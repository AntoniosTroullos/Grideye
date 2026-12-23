"""grid-risk-v1 outputs of the DC load flow: frequency, unserved range, redispatch by TSO, the N-1
watch list and the interconnector outage (interconnector-outage-v1)."""

import pytest

from engine.grid import dcflow, physics


def test_substation_outage_gives_the_unserved_range_and_a_frequency_event() -> None:
    r = dcflow.run(dcflow.FlowCase(disruption="substation_outage", bus_id=5103))
    assert r.unserved_range is not None
    assert r.unserved_range.low_mw == pytest.approx(r.unserved_mw)
    assert r.unserved_range.high_mw > r.unserved_range.low_mw
    assert r.unserved_range.high_mw - r.unserved_range.low_mw == pytest.approx(
        r.unserved_range.moved_by_backfeed_mw, abs=0.2
    )
    assert r.frequency is not None
    assert r.frequency.loss_mw > 0
    assert r.frequency.timeline[0].hz == 50.0
    assert r.frequency.timeline[-1].t_s == 900.0


def test_generation_trip_frequency_matches_the_trip_reason() -> None:
    r = dcflow.run(dcflow.FlowCase(disruption="generation_trip", country="BE", mw=3000))
    assert r.frequency is not None
    assert r.generation_trip is not None
    assert f"{r.frequency.nadir_hz:.3f} Hz" in r.generation_trip.reason
    assert r.frequency.load_shedding is (r.frequency.nadir_hz <= physics.UFLS_HZ)
    assert min(p.hz for p in r.frequency.timeline) >= r.frequency.nadir_hz - 1e-3


def test_nemo_outage_is_a_loss_of_import_and_of_infeed() -> None:
    r = dcflow.run(dcflow.FlowCase(disruption="interconnector_outage", interconnector="Nemo"))
    link = r.interconnector_outage
    assert link is not None
    assert link.key == "BE-GB"
    assert link.kind == "HVDC"
    assert link.lost_import_mw == pytest.approx(700.0)
    assert link.replaced_in_country_mw + link.replaced_from_abroad_mw == pytest.approx(700.0)
    assert link.frequency_event
    assert r.frequency is not None
    assert r.frequency.loss_mw == 700.0
    tso = {x.tso: x for x in r.redispatch_by_tso}
    for x in tso.values():
        # `mwh` has one decimal place, so the product can differ by 0.05 MWh x the cost.
        assert x.eur == pytest.approx(
            x.mwh * physics.REDISPATCH_EUR_MWH, abs=0.05 * physics.REDISPATCH_EUR_MWH + 1
        )
    assert r.n1_watch is not None
    assert r.n1_watch.new_lines


def test_alegro_outage_stays_inside_continental_europe() -> None:
    r = dcflow.run(dcflow.FlowCase(disruption="interconnector_outage", interconnector="alegro"))
    assert r.interconnector_outage is not None
    assert not r.interconnector_outage.frequency_event
    assert r.frequency is None


def test_ac_border_outage_opens_its_lines() -> None:
    r = dcflow.run(dcflow.FlowCase(disruption="interconnector_outage", interconnector="FR-BE"))
    link = r.interconnector_outage
    assert link is not None
    assert link.key == "BE-FR"
    assert link.opened_lines == len(r.open_branches)
    assert all(set(b.countries) == {"BE", "FR"} for b in r.open_branches)


def test_unknown_interconnector_is_refused() -> None:
    with pytest.raises(ValueError, match="interconnector outage needs"):
        dcflow.check_targets(
            dcflow.FlowCase(disruption="interconnector_outage", interconnector="Atlantis")
        )


def test_tso_areas() -> None:
    assert physics.tso_of("BE", 50.8, 4.4) == "Elia"
    assert physics.tso_of("DE", 52.5, 13.4) == "50Hertz"
    assert physics.tso_of("DE", 53.55, 10.0) == "50Hertz"
    assert physics.tso_of("DE", 48.1, 11.6) == "Other German TSOs"
