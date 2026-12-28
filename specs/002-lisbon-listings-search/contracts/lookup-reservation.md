# MCP reservation lookup contract

`lookup_reservation` takes `ticket_id`, an exact, nonblank string from the Lisbon ticket export. It returns a structured object containing `ticket_id`, `reservation_id`, `original_listing_id`, `check_in_date`, `check_out_date`, `party_size`, `bedrooms`, and `total_paid`.

Dates are ISO strings, counts are integers, and `total_paid` is a two-decimal EUR string. The fields describe the original booking. Guest names and messages are omitted. Blank or unknown ticket IDs produce an MCP error. Lookup and refund both use the startup copy of the ticket export.
