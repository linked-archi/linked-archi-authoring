# Order notifications

A design note, 2026-12-16.

The web shop sends the order e-mails today, and some customers get three for one order. The
**Notification service** replaces that: an application component that reads the order events
and sends one message for each change a customer cares about (confirmed, shipped, delivered), by
e-mail or SMS.

It reads from Order events only, and calls neither Payments nor the web shop.

The platform team owns it, and Ana is its product owner. A loyalty service might one day read the
same events; it is not planned.
