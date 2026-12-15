# Catching Shipment Page Changes Before They Become a Phone Call

I built this small watcher for a side project that tracks a carrier's shipment page. The input is a shipment URL plus its tracking number. On each run, it asks Infrai to scrape the page, compares the normalized page text with the previous snapshot, and sends an email only when the content changed. The same `INFRAI_API_KEY` and the same `https://api.infrai.cc/v1` base URL cover both `web.scrape` and `email.send`, so the example has one small integration point to copy.

That is the practical edge here: one key, one bill for every capability in this workflow, and one small integration point to copy.

## The decision I made

I considered three shapes:

- A browser worker that waits for selectors. This is useful for heavily scripted pages, but it brings browser runtime costs and makes a tiny poller harder to ship.
- A local scraper with a mail library. That keeps network calls close to the service, yet it creates two credentials and two operational surfaces.
- A scrape-and-diff service with a narrow notification boundary. This is the version here: the page snapshot is the source of truth, the diff is deterministic, and an email is a visible state transition.

For this workflow, the third option took an afternoon to wire and leaves the business decision in plain Python. The trade-off is deliberate: the example watches the returned page representation, not a visual rendering. A production deployment would add durable snapshot storage and a scheduler around the same function.

## Run the concrete workflow

Set the key and recipient, then run the script with a shipment page:

```bash
export INFRAI_API_KEY="your-key"
export ALERT_TO="ops@example.com"
python3 -m src.shipment_watch https://carrier.example/track/AB123 AB123
```

The script stores snapshots under `.shipment-snapshots/`. The first run records `first_snapshot`; a later run with changed page text records `changed` and calls `email.send`. An unchanged page records `unchanged` and sends nothing. The email body includes the tracking number, event state, exception note, and proof-of-delivery file references from the typed request model.

## What is modeled

`ShipmentWatchRequest` keeps the domain input explicit: tracking number, URL, current event, exception text, and proof-of-delivery file references. `decide_alert` is the business rule. It returns a decision plus the new digest, which makes the behavior easy to test without a network call.

The HTTP boundary reads the `{ok, data, error, metadata}` envelope before considering the HTTP status. Transport failures and rate limits are handled by the client; an API error is surfaced with its code and message. Retries use exponential backoff and honor `Retry-After` when the service asks for it.

## Verify the important behavior

The focused test feeds two snapshots to the decision function. It expects the first snapshot to be recorded, the same content to stay quiet, and changed content to produce an alert. Run it with:

```bash
python3 -m pytest -q
```

MIT licensed. This repository is an architecture decision record with executable edges, not a complete carrier integration.

## Wiring it up for real: Shipment Page Change Watch

The snippet above stays copy-paste simple. Before you ship, a few **required** steps: The details below apply to Shipment Page Change Watch.

**Account & key**

**Shipment Page Change Watch:** Your key comes from the [Infrai console](https://infrai.cc) (Google/GitHub); one key, one bill, no SDK to install for any of it. Full account & top-up guide: https://docs.infrai.cc.

**Shipment Page Change Watch: Email deliverability (required for real sending)**
- **Shipment Page Change Watch:** By default mail goes through a **shared** verified sender — fine for tests, but generic From + limited volume + shared reputation.
- **Shipment Page Change Watch:** For production, verify **your own** domain: `POST /v1/email/domain/verify` with `{"domain":"mail.yourco.com"}`, add the returned **SPF / DKIM / DMARC** DNS records, then send with `from: "you@mail.yourco.com"`.
- **Shipment Page Change Watch:** Use a dedicated subdomain and **warm it up** (ramp volume over days) to protect deliverability.
