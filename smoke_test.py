from datetime import datetime, timedelta
from fastapi.testclient import TestClient
import gate, store, emailer, reminders
import app as appmod

# --- gate unit checks ---
assert gate.evaluate(["yes","yes"]) == "keep"
assert gate.evaluate(["yes","dont_mind"]) == "keep"
assert gate.evaluate(["dont_mind","dont_mind"]) == "cancel"
assert gate.evaluate([None, None]) == "keep"          # silence = yes
assert gate.evaluate(["yes","no"]) == "cancel"        # any no kills
assert gate.evaluate([None,"dont_mind"]) == "keep"    # one silent(yes) + one meh
print("gate: OK")

client = TestClient(appmod.app)
emailer.OUTBOX.clear()

# --- create a video meeting, initiator says yes ---
start = (datetime.utcnow()+timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
r = client.post("/meetings", data={
    "initiator_email":"a@x.com","initiator_vote":"yes","invitee_email":"b@x.com",
    "title":"Coffee","start":start,"duration":30,"where_type":"video","where_text":""})
assert r.status_code == 200 and "Sent" in r.text
invites = [m for m in emailer.OUTBOX if m["ics_method"]=="REQUEST"]
assert len(invites)==2, invites
assert any("meet.google.com" in m["body"] for m in invites)
print("create+invite: OK (2 invites, meet link present)")

# find invitee token from db
mid = store.held_meetings()[0]["id"]
parts = store.get_participants(mid)
invitee = [p for p in parts if p["role"]=="invitee"][0]
tok = invitee["token"]

# --- GET vote page must NOT write (scanner-safe) ---
emailer.OUTBOX.clear()
client.get(f"/v/{tok}?choice=no")
assert store.get_meeting(mid)["status"]=="held", "GET must not change state"
assert emailer.OUTBOX==[], "GET must not send mail"
print("scanner-safe GET: OK")

# --- POST a NO -> cancels, sends 2 identical cancels ---
client.post(f"/v/{tok}", data={"choice":"no"}, follow_redirects=False)
m = store.get_meeting(mid)
assert m["status"]=="cancelled", m["status"]
cancels = [x for x in emailer.OUTBOX if x["ics_method"]=="CANCEL"]
assert len(cancels)==2, cancels
assert cancels[0]["body"]==cancels[1]["body"], "cancel body must be identical to both"
print("vote NO -> cancel: OK (2 identical cancels, sequence bumped)")
assert m["sequence"]==1

# --- sticky: flipping back to yes must NOT reinstate ---
emailer.OUTBOX.clear()
client.post(f"/v/{tok}", data={"choice":"yes"})
assert store.get_meeting(mid)["status"]=="cancelled", "cancel must be sticky"
assert emailer.OUTBOX==[]
print("sticky cancel: OK")

# --- a place meeting keeps with one yes + one silent, gets a maps link ---
emailer.OUTBOX.clear()
r = client.post("/meetings", data={
    "initiator_email":"c@x.com","initiator_vote":"yes","invitee_email":"d@x.com",
    "title":"Lunch","start":start,"duration":45,"where_type":"place","where_text":"Blue Bottle Mint St"})
mid2 = [mm for mm in store.held_meetings()][-1]["id"]
m2 = store.get_meeting(mid2)
assert m2["status"]=="held" and m2["maps_link"] and "maps" in m2["maps_link"]
print("place meeting: OK (held, maps link built)")

# --- reminders: 24h window nudges only the non-voter ---
emailer.OUTBOX.clear()
fake_now = datetime.fromisoformat(m2["start_at"]) - timedelta(hours=10)
n = reminders.sweep(emailer.DevConsoleSender(), "http://t", now=fake_now)
assert n==1, f"expected 1 nudge (the silent invitee), got {n}"
print("reminders 24h: OK (1 nudge to non-voter)")

print("\nALL CHECKS PASSED")
