# MCP tool contract

`search_open_listings` accepts these required arguments.

| Input | Type | Constraint |
|---|---|---|
| `check_in_date` | string | Calendar date in `YYYY-MM-DD` format |
| `check_out_date` | string | Same format, strictly after check-in |
| `party_size` | integer | At least 1, matched against `max_guests` |
| `bedrooms` | integer | At least 0, minimum required bedrooms |
| `max_nightly_price` | number | Finite, nonnegative maximum nightly EUR price |

The listing must have `status = available`, `available_from <= check_in_date`, `available_to >= check_out_date`, `max_guests >= party_size`, `bedrooms >=` the requested minimum, and `nightly_price <= max_nightly_price`. All boundaries are inclusive. Each row is assumed to cover one continuous stay and checkout marks its end. The caller supplies the price cap.

The structured response is an object with a `listings` array in CSV order. Each result uses the source column names `listing_id`, `title`, `neighborhood`, `bedrooms`, `max_guests`, `nightly_price` (JSON number), `available_from`, `available_to`, `status`, and `instant_book` (JSON boolean). No matches yields an empty array. Invalid requests produce an MCP error. A missing or malformed export prevents startup.

This tool reads the local inventory initialized from the snapshot at startup. Future searches exclude listings marked `on_hold` by [hold_booking](hold-booking.md). Restarting reloads the export and clears local holds. The server has no live inventory integration.
