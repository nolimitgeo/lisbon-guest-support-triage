# Lisbon source verification

The [ticket export](../../Lisbon%20Stranded%20Guest%20Tickets%20%2816%20Nov%202026%29.csv) has 60 unique records. Its original labels are 34 rebooking, 20 refund, and six safety. Of the rebooking cases, 28 requested rebooking, four requested a callback, and two had other stated requests. All 20 refund cases requested a refund.

The original safety labels cover medical need or injury, threats and fear, being a minor alone, and having nowhere safe to wait. The stated requests on those six records were two refunds, two rebookings, one callback, and one other request. A classifier that routes solely by the stated request would miss every one of them.

The [scenario policy](../../AirCover%20Rebooking%20and%20Refund%20Rules%20-%20Lisbon%20Check-In%20Incident.md) defines five safety conditions. The prototype also checks vulnerability while alone and credible safety uncertainty. The later safety refinement deliberately preserves a handoff for one case with alarming but ambiguous language. The original evaluation label remains in place. The current [project report](../../docs/stage3-project-report.md) separates observed results from mocked verification.

The local text rules provide an auditable baseline for familiar wording. Validation on unseen cases and languages remains open. The recorded results use local inventory and simulated actions.
