from tests.conftest import GROUP, PERSONAL, Env
from zotpair.errors import Exit


def test_first_run_creates_items(env: Env) -> None:
    zot = env.zot
    a = zot.add_item(PERSONAL, [env.root], title="Alpha", DOI="10.1/a")
    assert env.sync(execute=False) == Exit.OK, env.output
    assert env.sync() == Exit.OK, env.output
    group_items = zot.top_items(GROUP)
    assert len(group_items) == 1
    assert env.group_item(a) in group_items
    assert env.sync() == Exit.OK, env.output
    assert "Plan: 0 writes." in env.output, env.output
