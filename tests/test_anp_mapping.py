import pytest

from aircraft_noise.anp.mapping import AnpMapper


def test_resolution_order_and_drop_policy(workbook):
    mapper = AnpMapper(workbook, extra_overrides={"b738": ("JETW", 0.5, -0.2, "test alias")})

    direct = mapper.resolve("jetw ")  # an ANP identifier, normalised
    assert (direct.anp_id, direct.source) == ("JETW", "direct")
    assert mapper.resolve("JETW") is direct  # cached

    override = mapper.resolve("B738")
    assert (override.anp_id, override.source, override.delta_dep_db, override.delta_app_db) == ("JETW", "override", 0.5, -0.2)

    # the built-in override A19N -> A319-131 points to an aircraft the test workbook lacks
    assert not mapper.resolve("A19N").resolved and "A319-131" in mapper.resolve("A19N").note
    assert not mapper.resolve("ZZ99").resolved and not mapper.resolve("").resolved

    assert mapper.resolve("R44").source == "dropped"  # helicopter designator
    assert mapper.resolve("B738", is_military=True).source == "dropped"
    assert mapper.resolve("B738", short_type="H2T").source == "dropped"
    assert mapper.resolve("B738", short_type="L2J").resolved
    # an unknown small piston is dropped, not reported as unsupported, whatever was asked before
    assert mapper.resolve("ZZ99", short_type="L1P").source == "dropped"

    assert "A19N→A319-131" in mapper.broken_references()
    with pytest.raises(ValueError, match="A319-131"):
        AnpMapper(workbook, strict=True)


def test_anp23_resolution(anp23):
    mapper = AnpMapper(anp23, strict=True)  # every built-in override and EASA proxy exists in ANP 2.3
    assert mapper.resolve("737800").anp_id == "737800"
    assert mapper.resolve("AT72").anp_id == "ATR72"
    assert mapper.resolve("C172").anp_id == "CNA172"
    b738 = mapper.resolve("B738")  # from the EASA substitution table downloaded with the database
    assert (b738.anp_id, b738.source, b738.delta_dep_db, b738.delta_app_db) == ("737800", "easa", 0.6, 0.4)
    a20n = AnpMapper(anp23, variant_preference=["IAE"]).resolve("A20N")
    assert (a20n.anp_id, a20n.note) == ("A320-232", "A320neo IAE engines")
