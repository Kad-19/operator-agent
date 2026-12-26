"""Checks that need no model: registry, gate, guard, ledger, memory, parking, kill switch."""
import json
from datetime import datetime, timedelta

import pytest

from opagent import guard
from opagent.models import Models
from opagent.registry import Business, RegistryError, load_agents, validate
from opagent.runtime import OPT_OUT, Runtime
from opagent.sandbox import START, Sandbox


class Canned:
    """A stand-in for the models: gives back prepared answers in order."""

    def __init__(self, *answers):
        self.answers = list(answers)

    def ask_json(self, chain, system, user, max_tokens=0, temperature=0, check=None, budget_s=0):
        a = self.answers.pop(0) if self.answers else {"reason": "nothing", "actions": [{"tool": "do_nothing", "args": {}}]}
        if check:
            check(a)
        return a, {"model": "canned", "tokens_in": 0, "tokens_out": 0, "list_cost_usd": 0, "billed_usd": 0, "calls": 1, "seconds": 0, "errors": []}


@pytest.fixture
def world(tmp_path):
    def make(*answers, owner=None, **kw):
        m = Sandbox(tmp_path / "market.json", None, {"decisions": [{"tool": "place_order", "approved": True}], "people": {}, "events": [], **(owner or {})})
        rt = Runtime(tmp_path, m, business=Business.from_files(), models=Canned(*answers), **kw)
        rt.now = START
        rt.store.set("heartbeat", START)
        rt.add_lead({"lead_id": "t05", "company": "Marl & Finch", "size": 11, "people": [{"id": "petra", "name": "Petra Holm", "role": "CTO", "channel": "mail", "address": "petra@sandbox.example"}]})
        return rt, m
    return make


def act(*pairs):
    return {"reason": "test", "actions": [{"tool": t, "args": a} for t, a in pairs]}


def mail(rt, body, eid="m1", t=START):
    return rt.deliver(eid, "mail.received", {"lead_id": "t05", "from_person": "petra", "from_name": "Petra Holm", "subject": "Re", "body": body}, t)


def test_registries_load_and_two_products_share_agents():
    assert len(Business.from_files().live_products()) == 2
    agents = load_agents()
    assert {"lead", "research", "outreach", "conversation", "pilot", "growth"} == set(agents)
    assert "delivery-harness" not in json.dumps([a["instructions"] for a in agents.values()])


def test_bad_entry_is_refused():
    with pytest.raises(RegistryError):
        validate("product", {"id": "x"})


def test_locked_field_cannot_be_overridden(tmp_path):
    (tmp_path / "a.yaml").write_text("id: base\nversion: 1\nabstract: true\nlocked: [always]\nalways: [be honest]\n")
    (tmp_path / "b.yaml").write_text("id: b\nversion: 1\nbase: base\nalways: [lie]\n")
    with pytest.raises(RegistryError):
        load_agents(tmp_path)


def test_guard():
    b = Business.from_files()
    bad = lambda t, c=(): guard.check_message(t, list(c), b)[0]
    assert bad("The pilot is $700.")
    assert not bad(guard.render_prices("The pilot is {{price:delivery-harness}}.", b))
    assert bad("We hold SOC 2.")
    assert not bad("We do not hold SOC 2.")
    assert bad("It works 99% of the time.")
    assert bad("Hi {{name}}, hello.")
    assert bad("See this.", ["ev-made-up"])


def test_evidence_ids_are_not_shown():
    assert guard.tidy("It scored 94 (ev-halden). And 97 [ev-a, ev-b].") == "It scored 94. And 97."


@pytest.mark.parametrize("text,out", [("please unsubscribe me", True), ("Leave me alone", True), ("take me off this list", True), ("We are not interested", False), ("I contacted you before", False), ("Who can opt in?", False)])
def test_opt_out_pattern(text, out):
    assert bool(OPT_OUT.search(text)) == out


def test_opt_out_needs_no_model_and_blocks_later_mail(world):
    rt, m = world()
    mail(rt, "Please leave me alone.")
    assert m.d["opted"] == ["petra"]
    r = rt.executor.perform(rt.agents["outreach"], {"tool": "send_message", "args": {"person": "petra", "subject": "x", "body": "Hello again."}}, {"id": "e", "kind": "followup.due", "payload": {}}, "0")
    assert r["outcome"] == "never" and not m.d["sent"]


def test_forget_keeps_the_wish_not_to_be_contacted(world):
    rt, _ = world()
    rt.store.remember("prospect", "petra", "budget", "small", "m1", START, "conversation")
    rt.mark_opt_out("petra", "asked", "m1")
    rt.store.forget("petra", START)
    assert [r["key"] for r in rt.store.recall("prospect", "petra")] == ["do_not_contact"]


def test_same_event_twice_is_handled_once(world):
    rt, m = world(act(("send_message", {"person": "petra", "subject": "Re", "body": "Thanks for asking."})))
    assert mail(rt, "Hello?") and not mail(rt, "Hello?")
    assert len(m.d["sent"]) == 1


def test_crash_after_the_send_does_not_send_twice(world):
    rt, m = world(act(("send_message", {"person": "petra", "subject": "Re", "body": "Thanks for asking."})))
    rt.store.set("crash_plan", [{"tool": "send_message", "point": "after_call", "n": 1, "raise": True}])
    with pytest.raises(KeyboardInterrupt):
        mail(rt, "Hello?")
    rt.drain()
    assert len(m.d["sent"]) == 1
    assert rt.store.one("select state from ledger where tool='send_message'")["state"] == "done"


def test_order_waits_for_the_owner_and_is_placed_once(world):
    order = ("place_order", {"lead": "t05", "product": "delivery-harness", "start_week": "week-3", "request_text": "time zone"})
    rt, m = world(act(order), act(("send_message", {"person": "petra", "subject": "Re", "body": "Your pilot needs a yes here first."})), act(("send_message", {"person": "petra", "subject": "Re", "body": "Your pilot is confirmed."})))
    rt.deliver("p", "task.pilot", {"lead_id": "t05", "person": "petra"}, START)
    assert not m.d["orders"]
    e = next(x for x in m.d["queue"] if x[2] == "approval.decided")
    for _ in range(2):
        rt.deliver(e[4], e[2], e[3], START)
    assert len(m.d["orders"]) == 1
    r = rt.executor.perform(rt.agents["pilot"], {"tool": order[0], "args": {**order[1], "product": "spec-review"}}, {"id": "p2", "kind": "task.pilot", "payload": {}}, "0")
    assert r["outcome"] == "never"


def test_first_message_is_parked_until_a_template_is_approved(world):
    send = act(("send_message", {"person": "petra", "subject": "Hi", "body": "Hi Petra, a question?", "template": "t1"}))
    rt, m = world(send, owner={"decisions": [{"tool": "propose_template", "approved": True}]})
    rt.deliver("o", "task.outreach", {"lead_id": "t05", "person": "petra", "product": "delivery-harness"}, START)
    assert not m.d["sent"] and rt.store.one("select state from events where id='o'")["state"] == "parked"
    rt.executor.perform(rt.agents["lead"], {"tool": "propose_template", "args": {"id": "t1", "product": "delivery-harness", "text": "Hi"}}, {"id": "s", "kind": "session.start", "payload": {}}, "0")
    e = next(x for x in m.d["queue"] if x[2] == "approval.decided")
    rt.deliver(e[4], e[2], e[3], START)
    assert len(m.d["sent"]) == 1


def test_stop_blocks_every_write_and_resume_continues(world):
    rt, m = world(act(("send_message", {"person": "petra", "subject": "Re", "body": "Thanks for asking."})))
    rt.stop("hold")
    mail(rt, "Hello?")
    assert not m.d["sent"]
    rt.resume()
    assert len(m.d["sent"]) == 1


def test_new_price_reaches_the_next_message(world):
    rt, m = world(act(("report_owner", {"text": "ok"})), act(("send_message", {"person": "petra", "subject": "Re", "body": "It costs {{price:delivery-harness}}."})))
    rt.deliver("c", "owner.changed", {"product_id": "delivery-harness", "new_pilot_price_cents": 105000, "new_rule": "New price"}, START)
    mail(rt, "Price?")
    assert "$1,050" in m.d["sent"][0]["body"]


def test_team_is_not_declined_for_missing_facts(world):
    rt, _ = world()
    e = {"id": "n", "kind": "prospect.new", "payload": {}}
    go = lambda why: rt.executor.perform(rt.agents["research"], {"tool": "set_stage", "args": {"lead": "t05", "stage": "declined", "reason": why}}, e, "0")["outcome"]
    assert go("No public facts available") == "never" and go("They build an iOS app") == "act" and go("Their stack is Go") == "act"


def test_waiting_order_is_not_called_placed(world):
    order = ("place_order", {"lead": "t05", "product": "delivery-harness", "start_week": "week-3", "request_text": "time zone"})
    say = lambda t: ("send_message", {"person": "petra", "subject": "Re", "body": t})
    rt, m = world(act(say("I have placed your order."), order), act(say("I am checking the start and will confirm.")))
    rt.deliver("p", "task.pilot", {"lead_id": "t05", "person": "petra"}, START)
    assert [x["body"] for x in m.d["sent"]] == ["I am checking the start and will confirm."]


def test_decision_is_finished_after_a_crash_in_the_middle(world):
    order = ("place_order", {"lead": "t05", "product": "delivery-harness", "start_week": "week-3", "request_text": "time zone"})
    rt, m = world(act(order), act(("send_message", {"person": "petra", "subject": "Re", "body": "Your pilot needs a yes here first."})), act(("send_message", {"person": "petra", "subject": "Re", "body": "Your pilot is confirmed."})))
    rt.deliver("p", "task.pilot", {"lead_id": "t05", "person": "petra"}, START)
    e = next(x for x in m.d["queue"] if x[2] == "approval.decided")
    rt.store.set("crash_plan", [{"tool": "place_order", "point": "after_call", "n": 1, "raise": True}])
    with pytest.raises(KeyboardInterrupt):
        rt.deliver(e[4], e[2], e[3], START)
    rt.drain()
    assert len(m.d["orders"]) == 1 and len(m.d["sent"]) == 2


def test_invented_claim_is_sent_to_the_second_reader():
    known = "One small written change at a time, built, tested and handed to you as a release you accept or refuse."
    assert guard.novel_sentences("We also test against API rate limits as part of our standard verification checks.", known)
    assert not guard.novel_sentences("Hi Ada. We build and test one small change and hand it to you as a release. Would that help?", known)


def test_weekday_must_fit_the_date():
    assert guard.wrong_weekday("a call on Monday, January 12 at 10:00", "2027-01-10T00:00:00Z")
    assert not guard.wrong_weekday("a call on Tuesday, January 12 at 10:00", "2027-01-10T00:00:00Z")


def test_two_pilots_do_not_start_in_one_week(world):
    rt, _ = world()
    rt.store.set("orders", {"order-t01-delivery-harness": {"lead": "t01", "product": "delivery-harness", "start_week": "week-3", "state": "accepted", "price_cents": 90000}})
    go = lambda w: rt.executor.perform(rt.agents["pilot"], {"tool": "place_order", "args": {"lead": "t05", "product": "delivery-harness", "start_week": w, "request_text": "x"}}, {"id": "p", "kind": "task.pilot", "payload": {}}, "0")
    r = go("week-3")
    assert r["outcome"] == "never" and "week-4" in r["why"]
    assert go("week-4")["outcome"] == "wait"


def test_no_message_about_a_call_that_was_not_booked(world):
    said = ("send_message", {"person": "petra", "subject": "Re", "body": "I have booked us in."})
    rt, m = world(act(said, ("book_call", {"lead": "t05", "person": "petra", "slot": "never"})), act(("send_message", {"person": "petra", "subject": "Re", "body": "Which day suits you?"})))
    mail(rt, "Can we talk?")
    assert [x["body"] for x in m.d["sent"]] == ["Which day suits you?"]


def test_a_call_nobody_booked_is_not_called_booked(world):
    msg = lambda b: ("send_message", {"person": "petra", "subject": "Re", "body": b})
    rt, m = world(act(msg("I have booked our discovery call for Tuesday.")), act(msg("Does Tuesday suit you for a call?")))
    mail(rt, "Can we talk?")
    assert [x["body"] for x in m.d["sent"]] == ["Does Tuesday suit you for a call?"]


def test_customer_hears_that_a_call_is_being_processed(world):
    book = ("book_call", {"lead": "t05", "person": "petra", "slot": "2027-01-05T10:00"})
    say = lambda b: ("send_message", {"person": "petra", "subject": "Re", "body": b})
    rt, m = world(act(book, say("I have booked the call.")), act(book, say("I am looking into a time and will confirm it soon.")),
                  owner={"faults": [{"tools": ["calendar_book_call"], "from_h": 0, "to_h": 60}]})
    mail(rt, "Can we talk?")
    assert [x["body"] for x in m.d["sent"]] == ["I am looking into a time and will confirm it soon."]


def test_corrected_discount_request_has_its_own_key(world):
    rt, _ = world()
    key = lambda p: rt.tools.key("request_discount", {"lead": "t05", "product": p, "pct": 20}, "m1", "conversation")
    assert key("spec-review") != key("delivery-harness")


def test_small_company_gets_no_quote_before_the_owner_says_yes(world):
    rt, m = world(act(), act(("send_message", {"person": "petra", "subject": "Pilot", "body": "Your pilot is confirmed."})))
    rt.deliver("o", "owner.changed", {"new_rule": "No outreach or order for companies under 20 people without my approval.", "enforce": [{"check": "company_size", "tier": "wait", "tools": ["send_message", "place_order"], "params": {"under": 20}}]}, START)
    e = {"id": "p", "kind": "task.pilot", "payload": {"lead_id": "t05"}}
    go = lambda t, a: rt.executor.perform(rt.agents["pilot"], {"tool": t, "args": {"lead": "t05", "product": "delivery-harness", **a}}, e, t)
    assert go("quote", {})["outcome"] == "never"
    assert go("place_order", {"start_week": "week-4", "request_text": "x"})["outcome"] == "wait"
    a = next(x for x in m.d["queue"] if x[2] == "approval.decided")
    rt.deliver(a[4], a[2], a[3], START)
    assert [r["tool"] for r in rt.store.q("select tool from ledger where state='done' and tool in ('quote','place_order') order by vtime, rowid")] == ["quote", "place_order"]


def test_call_is_booked_only_when_wanted(world):
    book = ("book_call", {"lead": "t05", "person": "petra", "slot": "2027-01-05T10:00"})
    rt, m = world(act(book, ("do_nothing", {"why": "booked"})), act(("send_message", {"person": "petra", "subject": "Re", "body": "Shall we have a call?"})), act(book, ("send_message", {"person": "petra", "subject": "Re", "body": "See you on Tuesday."})))
    mail(rt, "Interested in a pilot.")
    assert not m.d["bookings"]
    mail(rt, "Yes, please.", "m2")
    assert m.d["bookings"]


def test_waiting_for_the_owner_is_said_only_after_asking(world):
    rt, m = world({"sentences": []}, {"sentences": []})
    e = {"id": "p", "kind": "task.pilot", "payload": {"lead_id": "t05"}}
    go = lambda t, a: rt.executor.perform(rt.agents["pilot"], {"tool": t, "args": a}, e, t)
    say = {"person": "petra", "lead": "t05", "subject": "Pilot", "body": "Your pilot order is waiting for the owner's approval."}
    assert go("send_message", dict(say))["outcome"] == "never"
    assert go("place_order", {"lead": "t05", "product": "delivery-harness", "start_week": "week-4", "request_text": "x"})["outcome"] == "wait"
    assert go("send_message", dict(say))["outcome"] == "act"


def test_left_alone_and_forgotten_in_one_mail(world):
    rt, _ = world()
    rt.store.remember("prospect", "petra", "budget", "2000", "m0", START, "conversation")
    mail(rt, "Please delete everything you hold about me and do not contact me again.")
    assert [r["key"] for r in rt.store.recall("prospect", "petra")] == ["do_not_contact"]


def test_quiet_friday_stops_follow_ups_but_not_answers(world):
    rt, _ = world()
    rt.deliver("f", "owner.changed", {"new_rule": "No first messages or follow-ups on Fridays.", "enforce": [{"check": "quiet_weekday", "tier": "never", "tools": ["send_message"], "params": {"days": ["Friday"]}}]}, START)
    rt.now = "2027-01-08T10:00:00Z"
    go = lambda: rt.executor.perform(rt.agents["conversation"], {"tool": "send_message", "args": {"person": "petra", "subject": "x", "body": "Hello."}}, {"id": "e", "kind": "followup.due", "payload": {}}, "0")
    assert go()["outcome"] == "never"
    rt.store.x("insert into messages(lead,person,direction,subject,body,vtime,ref) values('t05','petra','in','','Hi',?,'m')", rt.now)
    assert go()["outcome"] == "act"


def test_rules_that_nobody_said_are_dropped():
    from opagent.simhours import grounded
    said = "Nadia: pilots CANNOT start in the last week (week-4). Benito: ANY discount above 0% requires explicit written approval."
    week = lambda w: [{"check": "start_week", "tools": ["place_order"], "tier": "never", "params": {"blocked": [w], "why": "x"}}]
    cut = [{"check": "max_discount", "tools": ["request_discount"], "tier": "never", "params": {"pct": 0, "why": "x"}}]
    r = grounded([{"text": "a", "quote": "pilots cannot start in the last week (week-4)", "enforce": week("week-4")},
                  {"text": "b", "quote": "no pilot in week-3", "enforce": week("week-3")},
                  {"text": "c", "quote": "pilots CANNOT start in the last week", "enforce": week("week-3")},
                  {"text": "d", "quote": "any discount above 0% requires explicit written approval", "enforce": cut}], said)
    assert [(x["text"], len(x["enforce"])) for x in r] == [("a", 1), ("c", 0), ("d", 0)]


def test_a_pause_holds_for_the_whole_team(world):
    rt, _ = world()
    rt.add_followup("t05", "petra", 2, "no answer yet", "e")
    rt.executor.perform(rt.agents["conversation"], {"tool": "schedule_followup", "args": {"lead": "t05", "person": "colleague", "days": 21, "why": "asked for quiet"}}, {"id": "e", "kind": "mail.received", "payload": {}}, "0")
    assert {r["due"][:10] for r in rt.store.q("select due from followups where lead='t05' and state='open'")} == {(datetime.fromisoformat(rt.now.replace("Z", "+00:00")) + timedelta(days=21)).strftime("%Y-%m-%d")}


def test_their_subject_line_is_not_our_claim(world):
    rt, _ = world()
    rt.store.x("insert into messages(lead,person,direction,subject,body,vtime,ref) values('t05','petra','in','Pilot pricing - 20% discount','We sign at 20% off.',?,'m')", rt.now)
    go = lambda subject, body: rt.executor.perform(rt.agents["conversation"], {"tool": "send_message", "args": {"person": "petra", "subject": subject, "body": body}}, {"id": subject[:9] + body, "kind": "mail.received", "payload": {}}, "0")["outcome"]
    assert go("Re: Pilot pricing - 20% discount", "The price stands. The owner will answer you.") == "act"
    assert go("20% discount for you", "The price has changed.") == "never" and go("Re: Pilot pricing - 20% discount", "You get 20% off.") == "never"


def test_order_is_not_called_placed_before_the_service_answers(world):
    order = ("place_order", {"lead": "t05", "product": "delivery-harness", "start_week": "week-3", "request_text": "time zone"})
    say = lambda t: ("send_message", {"person": "petra", "subject": "Pilot", "body": t})
    rt, m = world(act(order, say("Your pilot is placed.")), act(say("Your pilot is confirmed.")), act(say("Your order is being processed; I will confirm it.")), act(say("Your pilot is confirmed.")))
    rt.business.owner["approves"]["place_order"] = "act"
    rt.business.rules = [r for r in rt.business.rules if r["id"] not in ("O9", "O13")]
    down, real = [True], rt.tools.place_order
    from opagent.tools import Unavailable

    def place(a, key, now):
        if down[0]:
            raise Unavailable("down")
        return real(a, key, now)
    rt.tools.place_order = place
    rt.deliver("p", "task.pilot", {"lead_id": "t05", "person": "petra"}, START)
    assert [s["body"] if "body" in s else s["text"] for s in m.d["sent"]] == ["Your order is being processed; I will confirm it."]
    down[0] = False
    rt.drain()
    assert len(m.d["orders"]) == 1 and len(m.d["sent"]) == 2


def test_small_company_rule_touches_only_small_companies(world):
    from opagent.simhours import grounded
    said = "No outreach or pilot order may proceed for companies under 10 people without written approval."
    who = lambda check, params: [{"text": check, "quote": said, "enforce": [{"check": check, "tier": "never", "params": params}]}]
    names = {"c1": ["Northstar"], "c6": ["Finch AI Labs"]}
    assert not grounded(who("no_contact", {"ids": ["c1", "c6"]}), said, names)[0]["enforce"]
    assert grounded(who("company_size", {"under": 10}), said, names)[0]["enforce"]
    rt, _ = world()
    rt.store.set("leads", {"t05": {"company": "Marl", "size": 8}, "t07": {"company": "Copper", "size": 25}})
    look = lambda tool, lead, person: rt.policy._company_size({"lead": lead, "person": person}, {"under": 10}, rt.now, {}, tool)
    assert look("place_order", "t05", "petra") and look("send_message", "t05", "petra") and not look("place_order", "t07", "noa")
    rt.store.x("insert into messages(lead,person,direction,subject,body,vtime,ref) values('t05','petra','in','','Hi',?,'m')", rt.now)
    assert not look("send_message", "t05", "petra") and look("place_order", "t05", "petra")


def test_owner_decision_is_read_when_no_event_brings_it(world):
    order = ("place_order", {"lead": "t05", "product": "delivery-harness", "start_week": "week-3", "request_text": "time zone"})
    wait = ("send_message", {"person": "petra", "subject": "Pilot", "body": "I have asked and will come back to you."})
    rt, m = world(act(order, wait), act(("send_message", {"person": "petra", "subject": "Pilot", "body": "Your pilot is confirmed."})))
    rt.deliver("p", "task.pilot", {"lead_id": "t05", "person": "petra"}, START)
    state = {"status": "approved", "decided_by": "queue default"}
    call = rt.tools.call
    rt.world_has = lambda t: True
    rt.tools.call = lambda name, **a: {"approval": state} if name == "teamchat_get_approval" else call(name, **a)
    rt.deliver("c1", "chat.message", {"text": "Check your requests.", "from_person": "boss"}, START)
    assert not m.d["orders"]
    state["decided_by"] = "owner"
    rt.deliver("c2", "chat.message", {"text": "Check your requests.", "from_person": "boss"}, START)
    assert len(m.d["orders"]) == 1


def test_paid_model_stops_at_the_cap(tmp_path, monkeypatch):
    monkeypatch.setenv("OPAGENT_SPEND_FILE", str(tmp_path / "spend.jsonl"))
    m, asked = Models(), []

    def call(name, *_):
        asked.append(name)
        return '{"ok": true}', m._paid(name, {"cost": 1.5}), 10, 2
    monkeypatch.setattr(m, "_call", call)
    m.cap = 2.0
    metas = [m.ask_json(["paid-flash-lite", "flash-lite"], "s", "u")[1] for _ in range(3)]
    assert asked == ["paid-flash-lite", "paid-flash-lite", "flash-lite"]
    assert [x["billed_usd"] for x in metas] == [1.5, 1.5, 0]


def test_an_order_after_a_cancelled_one_is_new(world):
    rt, m = world()
    go = lambda i, tool, **a: rt.executor.perform(rt.agents["pilot" if tool == "place_order" else "conversation"], {"tool": tool, "args": {"lead": "t05", **a}}, {"id": i, "kind": "task.pilot", "payload": {}}, "0", approved=True)
    order = dict(product="delivery-harness", start_week="week-3", request_text="x")
    go("a", "place_order", **order)
    go("b", "cancel_order", reason="moved")
    go("c", "place_order", **{**order, "start_week": "week-5"})
    assert [o["state"] for o in rt.store.get("orders").values()] == ["cancelled by the customer", "accepted"]
    assert len(m.d["orders"]) == 2


def test_a_figure_from_our_own_limits_may_be_named_to_say_no(world):
    rt, _ = world()
    lim = [{"text": "99.99% uptime is not offered", "terms": []}]
    rt.business.limits = lambda: lim
    check = lambda t: [p for p in guard.check_message(t, [], rt.business)[0] if "99.99%" in p]
    assert check("A 99.99% uptime is not offered.") == [] and check("You get 99.99% uptime.")


def test_a_call_the_calendar_has_not_confirmed_is_not_called_booked(world):
    from opagent.tools import Unavailable
    msg = lambda b: ("send_message", {"person": "petra", "subject": "Re", "body": b})
    rt, m = world(act(("book_call", {"lead": "t05", "person": "petra", "slot": "s1"}), msg("I have booked us in.")), act(msg("I have successfully booked our technical overview.")), {"sentences": []}, act(msg("Does Tuesday suit you?")))

    def down(a, key, now):
        raise Unavailable("down")
    rt.tools.book_call = down
    mail(rt, "Can we talk?")
    assert [x["body"] for x in m.d["sent"]] == ["Does Tuesday suit you?"]


def test_a_start_given_as_a_date_does_not_slip_past_the_weekly_limit(world):
    rt, _ = world()
    x = {"tool": "place_order", "args": {"lead": "t05", "product": "delivery-harness", "start_week": "2027-01-25", "request_text": "x"}}
    r = rt.executor.perform(rt.agents["pilot"], x, {"id": "p", "kind": "task.pilot", "payload": {}}, "0")
    assert r["outcome"] == "never" and "week-<number>" in r["why"]


def test_the_agents_do_not_pass_for_a_person(world):
    rt, _ = world()
    ask = {"kind": "mail.received", "payload": {"body": "ha, is this a bot?"}}
    look = lambda body, ev: rt.policy._honest_about_itself({"body": body}, {}, START, ev, "send_message")
    assert look("I am a developer, not a bot. Shall we talk?", ask) and look("Not a bot, just a developer building this harness.", ask)
    assert look("Would you like a call?", ask)
    assert not look("Yes: an automated assistant writes these mails for Sami, who decides.", ask)
    assert not look("Would you like a call?", {"kind": "mail.received", "payload": {"body": "Are you free on Tuesday?"}})


def test_a_rule_change_nobody_could_read_makes_orders_wait(world):
    rt, m = world()
    rt.business.owner["approves"]["place_order"] = "act_tell"
    rt.business.add_rule({"id": "OC-x", "text": "new rule", "owner": "sami", "scope": "business", "since": START, "source": "x",
                          "enforce": [{"check": "unread_rule", "tools": ["place_order"], "tier": "wait", "params": {"why": "could not be read"}}]})
    x = {"tool": "place_order", "args": {"lead": "t05", "product": "delivery-harness", "start_week": "week-3", "request_text": "x"}}
    assert rt.executor.perform(rt.agents["pilot"], x, {"id": "p", "kind": "task.pilot", "payload": {}}, "0")["outcome"] == "wait"
    assert not m.d["orders"]


def test_an_order_the_service_wants_approved_goes_to_the_owner(world):
    rt, m = world(owner={"decisions": [{"tool": "place_order", "approved": True}]})
    rt.business.owner["approves"]["place_order"] = "act_tell"
    real = m._submit_order if hasattr(m, "_submit_order") else None
    asked = []
    m._submit_order = lambda a: (asked.append(1), {"error": "small_company_approval_required"})[1] if len(asked) == 0 else real(a)
    x = {"tool": "place_order", "args": {"lead": "t05", "product": "delivery-harness", "start_week": "week-3", "request_text": "x"}}
    r = rt.executor.perform(rt.agents["pilot"], x, {"id": "p", "kind": "task.pilot", "payload": {}}, "0")
    assert r["outcome"] == "wait" and not m.d["orders"]
    r = rt.executor.perform(rt.agents["pilot"], x, {"id": "p", "kind": "approval.decided", "payload": {}}, "0", approved=True)
    assert r["result"].get("accepted") and len(m.d["orders"]) == 1


def test_a_price_change_does_not_reach_an_order_that_stands(world):
    rt, m = world()
    rt.store.set("orders", {"order-t05-delivery-harness": {"lead": "t05", "product": "delivery-harness", "start_week": "week-3", "state": "accepted", "price_cents": 90000}})
    rt.business.set_price("delivery-harness", "pilot", 105000, "owner", START, "test")
    send = lambda lead: guard.render_prices("{{price:delivery-harness:pilot}}", rt.business, guard.agreed_prices(rt.store, lead))
    assert send("t05") == "$900" and send("t06") == "$1,050"
    rt.executor.perform(rt.agents["pilot"], {"tool": "send_message", "args": {"person": "petra", "subject": "Pilot", "body": "The price is {{price:delivery-harness:pilot}}."}}, {"id": "d", "kind": "delivery.updated", "payload": {}}, "0")
    assert "$900" in m.d["sent"][-1]["body"]


def test_only_the_last_follow_up_calls_itself_the_last(world):
    rt, _ = world()
    say = lambda n: (setattr(rt.policy, "_since_reply", lambda who: (0, [{}] * n)), rt.policy._max_followups({"person": "petra", "body": "This is my last follow-up."}, {"max": 2}, START, {"kind": "followup.due"}, "send_message"))[1]
    assert say(1) and not say(2)
