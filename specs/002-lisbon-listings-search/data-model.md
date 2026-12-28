# Data model

- **Search request** uses ISO calendar dates with checkout after check-in, a positive integer party size, a nonnegative integer minimum bedroom count, and a finite nonnegative maximum nightly price in EUR.
- **Listing snapshot** uses the source ID, title, neighborhood, bedrooms, maximum guests, price, availability dates, status, and instant-book flag. IDs are unique and nonblank. Counts, price, dates, status, and the flag must parse successfully.
- **Search response** contains a listings array with the matching rows' selected fields described in the tool contract. CSV dates remain ISO strings and the instant-book flag becomes a JSON boolean.
- **Hold request** uses an exact, nonblank source listing ID. Only `available` can transition to `on_hold`. The response contains the listing ID and its new status. The transition is stored in the server process.
- **Reservation** is keyed by the ticket export's exact, nonblank `ticket_id`. The booking fields and EUR `total_paid` are loaded once from that export. Lookup and simulated refunds share the same record.
- **Simulated refund** is keyed by ticket ID in the server process. The amount is positive, in whole EUR cents, and at most the reservation's `total_paid`. A ticket can have one recorded refund per process.
