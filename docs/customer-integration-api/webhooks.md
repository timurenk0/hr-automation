# Webhooks

How we tell a customer's system that something happened, so it does not have to keep asking.

Status: `Planned`.

## Setting one up

An organisation admin adds an address and chooses events in the portal, and is shown a
signing secret once ([api-keys.md](../customer-portal/organisation-settings/api-keys.md)).

## Events

| Event | When |
|---|---|
| `applicant.evaluated` | Processing finished; an evaluation exists |
| `applicant.failed` | Processing failed after its retries |
| `applicant.stage_changed` | A person moved the card, rejected, or brought back |
| `applicant.deleted` | By a person, by the API, or by retention |
| `position.opened`, `position.closed` | |

## What is sent

A `POST` with a JSON body:

```json
{
  "id": "evt_…",
  "type": "applicant.evaluated",
  "created_at": "2026-11-13T09:24:11Z",
  "organisation_id": "…",
  "data": {
    "applicant_id": "…",
    "position_id": "…",
    "external_id": "A-88213",
    "processing_state": "done"
  }
}
```

And these headers:

| Header | |
|---|---|
| `X-Signature` | An HMAC-SHA256 of the timestamp and the body, with the endpoint's secret |
| `X-Timestamp` | When we sent it |
| `X-Event-Id` | The same as `id`, for spotting a repeat |

## Delivery

- Any `2xx` within ten seconds is accepted.
- Anything else is tried again with growing gaps, for 24 hours, then given up.
- The portal shows each endpoint's recent deliveries and what came back, and can send one
  again.
- An endpoint that fails for days is switched off, and organisation admins are emailed.

## Rules

- **An event carries ids and a state, never content.** No name, no score, no evidence. The
  customer's system fetches what it needs with a `read` key
  ([endpoints.md](endpoints.md)). A webhook address can be mistyped; the wrong server should
  learn nothing.
- **Every event is signed.** The receiver checks the signature and that the timestamp is
  recent, and refuses anything else.
- **An event may arrive twice, or out of order.** The receiver uses the event's id to ignore
  a repeat, and asks the API for the current state rather than trusting the order.
- **Only `https` addresses, and never an internal one.** An address that resolves to a
  private network is refused, so a webhook cannot be used to reach inside ours.
- **A webhook goes to the organisation's endpoints for events in every team.** Whoever sets
  one up is an organisation admin, who sees every team anyway.
- **Webhooks are a convenience, not the record.** The API is. A missed event loses nothing.

## Undecided

- **Choosing events per team.**
- **How long we keep the list of deliveries.**
- **Changing the signing secret** without missing events in between.

## Not now

Delivery to a queue or by email instead of an address. Events about comments and votes.
