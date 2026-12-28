# Source review

The local Lisbon Open Listings Export contains 450 unique listing IDs, with 314 available, 104 on hold, and 32 booked. Its columns are `listing_id`, `host_id`, `neighborhood`, `bedrooms`, `max_guests`, `title`, `nightly_price`, `available_from`, `available_to`, `status`, `instant_book`, and `rating`. Rating is blank in 23 rows and is outside the search contract.

The AirCover ruling specifies `available_from <= check_in_date` and `available_to >= check_out_date`. Each row describes one continuous interval. The checkout day ends the stay, so an availability end equal to checkout qualifies. The export has no live inventory or per-night gaps.

Use the caller's EUR price ceiling, with no automatic markup. Keep export order, return every match, and include instant-book eligibility as metadata. Host identifiers and ratings are outside the result contract.
