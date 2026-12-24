"""Check that visibility rules are stored, stay hidden from agents, and match what agents saw."""

import unittest

from doagent import Session
from doagent.core.adapters import InMemorySharedData
from doagent.core.topology import TopologyConfig
from doagent.interface.shared_data import ReadScope


def _session(mode, *, level=1, **extra):
    """Return a memory session with one topology."""
    topology = {"mode": mode, **extra.pop("topology", {})}
    return Session.from_config({
        "shared_data": {"type": "memory"},
        "run_config": {"logging_level": level},
        "topology": topology,
        **extra,
    })


def _rebuilt_scope(rules, reader):
    """Return what one agent may read, using only a stored rules record."""
    if rules["topology"] == "peer_to_peer":
        return ReadScope(reader, tuple({reader, *rules["peers"].get(reader, [])}))
    if rules["topology"] == "federated" and reader != rules["hub_id"]:
        return ReadScope(reader, (rules["hub_id"],), ("agent_update", "message"))
    return ReadScope(reader)


class UnknownTopologyTests(unittest.TestCase):
    """An unknown topology name stops the session instead of opening every record."""

    def test_config_with_unknown_mode_is_refused(self):
        with self.assertRaisesRegex(ValueError, "peer_to_peer"):
            _session("peer-to-peer")

    def test_direct_session_with_unknown_mode_is_refused(self):
        with self.assertRaises(ValueError):
            Session(InMemorySharedData(), topology=TopologyConfig(mode="mesh"))

    def test_missing_mode_and_letter_case_still_work(self):
        self.assertEqual(Session.from_config({}).topology_mode, "centralised")
        self.assertEqual(_session("Federated").topology_mode, "federated")


class StoredRulesTests(unittest.TestCase):
    """The rules are stored once at the start and again on each change."""

    def test_rules_come_before_the_first_record(self):
        session = _session("federated", hub_id="lead")
        self.assertEqual(list(session.shared_data.list()), [])
        session.record_update("a", {"n": 1})
        session.record_update("a", {"n": 2})
        records = list(session.shared_data.list())
        self.assertEqual([r.kind for r in records], ["visibility", "agent_update", "agent_update"])
        self.assertEqual(records[0].payload, {"topology": "federated", "hub_id": "lead"})

    def test_a_failed_first_write_does_not_lose_the_rules(self):
        session = _session("centralised")
        store = session.shared_data
        real = store.write_many
        store.write_many = lambda records: (_ for _ in ()).throw(OSError("disk full"))
        with self.assertRaises(OSError):
            session.record_update("a", {"n": 1})
        store.write_many = real
        session.record_update("a", {"n": 1})
        self.assertEqual([r.kind for r in store.list()], ["visibility", "agent_update"])

    def test_level_zero_stores_no_rules(self):
        session = _session("centralised", level=0)
        session.record_update("a", {"n": 1})
        self.assertEqual(session.inspect("visibility"), [])

    def test_no_agent_is_shown_the_rules(self):
        for mode in ("centralised", "federated", "peer_to_peer"):
            session = _session(mode, topology={"visibility": {"a": ["b"], "b": ["a"]}})
            session.record_update("a", {"n": 1})
            self.assertEqual(len(session.inspect("visibility")), 1)
            for agent in ("a", "b", "hub"):
                with self.subTest(mode=mode, agent=agent):
                    self.assertEqual(session.visible_records(agent, kind="visibility"), [])
                    kinds = {record.kind for record in session.visible_records(agent)}
                    self.assertNotIn("visibility", kinds)

    def test_only_a_real_change_stores_the_rules_again(self):
        session = _session(
            "peer_to_peer", participation=True, topology={"visibility": {"a": ["b"], "b": ["a"]}},
        )
        session.register_participant("a")
        session.register_participant("b")
        self.assertEqual(len(session.inspect("visibility")), 1)
        session.register_participant("c")
        session.deregister_participant("b")
        peers = [record.payload["peers"] for record in session.inspect("visibility")]
        self.assertEqual(peers, [
            {"a": ["b"], "b": ["a"]},
            {"a": ["b", "c"], "b": ["a", "c"], "c": ["a", "b"]},
            {"a": ["c"], "c": ["a"]},
        ])

    def test_stored_rules_rebuild_what_each_agent_could_read(self):
        """The latest rules at a position give the same ids as the live session did then."""
        for mode in ("centralised", "federated", "peer_to_peer"):
            session = _session(mode, participation=True, topology={"visibility": {"a": ["b"]}})
            seen = []
            steps = [
                lambda: session.register_participant("a"),
                lambda: session.record_update("b", {"n": 1}),
                lambda: session.register_participant("c"),
                lambda: session.record_update("c", {"n": 2}),
                lambda: session.record_update("hub", {"n": 3}),
                lambda: session.deregister_participant("c"),
                lambda: session.record_update("a", {"n": 4}),
            ]
            for step in steps:
                step()
                count = len(list(session.shared_data.list()))
                for agent in ("a", "b", "c", "hub"):
                    seen.append((agent, count, [r.id for r in session.visible_records(agent)]))
            log = list(session.shared_data.list())
            for agent, count, ids in seen:
                before = log[:count]
                rules = [r for r in before if r.kind == "visibility"][-1].payload
                scope = _rebuilt_scope(rules, agent)
                with self.subTest(mode=mode, agent=agent, records=count):
                    self.assertEqual([r.id for r in before if scope.allows(r)], ids)


if __name__ == "__main__":
    unittest.main()
