# ADR-0013: A stock service in the warehouse

Status: accepted, 2026-12-15.

## Context

Product pages ask what is in stock every time they load. The Warehouse application answers
those questions, beside picking and packing.

## Decision

The **Stock service**, a new application component, is part of the Warehouse. It alone reads
the stock figures, and it answers the stock questions of the web shop.

We considered letting the stock service follow the order events to keep its figures current.
We do not do that now.
