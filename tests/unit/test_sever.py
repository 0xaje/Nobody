import pytest
import virtax

from nobody.sever import let_go, strangers


def test_only_layers_our_machines_wrote_are_ours():
    under = ["mch_source.18f6", "mch_copy.18f7", "mch_copyx.18f8"]
    assert strangers(under, {"mch_copy"}) == ["mch_source.18f6", "mch_copyx.18f8"]
    assert strangers(["mch_copy.1", "mch_apart.2"], {"mch_copy", "mch_apart"}) == []
    assert strangers(["nameless"], {"nameless"}) == ["nameless"]


def test_a_disk_still_held_is_asked_for_again_and_then_given_up():
    asked = []

    def held_twice():
        asked.append(1)
        if len(asked) < 3:
            raise virtax.Conflict(None, "held")
        return "copied"

    assert let_go(held_twice) == "copied"

    def always():
        raise virtax.Conflict(None, "held")

    with pytest.raises(virtax.Conflict):
        let_go(always, 0)
