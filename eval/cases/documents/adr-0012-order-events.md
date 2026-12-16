# ADR-0012: Publish order changes as events

Status: accepted, 2026-12-15.
Deciders: Dana, Lee, Sam and Kim.

## Context

The web shop takes an order in one request: it writes the order, calls Payments to take the
payment, and calls the Warehouse to reserve the stock. When Payments is slow, checkout is slow;
when the Warehouse runs its nightly batch, orders fail.

## Decision

We introduce **Order events**, an application component that publishes every change of an order
once, in order. The web shop publishes each change to it. Payments, the Warehouse and the
Notification service read from it; Payments publishes the outcome of each payment back to it.

Order events keeps the **order history**, every version of every order, and is the only one to
write it.

## Consequences

- Checkout no longer waits for Payments or the Warehouse.
- The direct calls from the web shop to Payments and to the Warehouse are removed once the feed
  is live.
- A new consumer can replay the history from the first order.
