# Lisbon source verification

Reviewed the repo's [ticket CSV](../../Lisbon%20Stranded%20Guest%20Tickets%20%2816%20Nov%202026%29.csv) and [AirCover ruling](../../AirCover%20Rebooking%20and%20Refund%20Rules%20-%20Lisbon%20Check-In%20Incident.md). The 60 unique IDs and both complete handoff ID lists match the CSV. Of the 34 rebookings, 28 explicitly request rebooking. The four callback rows are 0017, 0039, 0049 and 0059. The two other rows are 0029 and 0060. All 20 refunds explicitly request refunds. The messages for 0005, 0022 and 0041 show frustration and ask for replacement lodging. In 0022, the surrounding text supports a figurative reading of “dying out here.”

| Ticket suffix | Stated request | Message evidence and policy basis |
|---|---|---|
| 0007 | Refund | Bleeding knee and difficulty standing establish injury. |
| 0015 | Callback | Age 16 and traveling alone establish an unaccompanied minor. Low battery and nowhere to go add concern about where to wait. |
| 0023 | Rebooking | Asked to leave the café and explicitly has nowhere safe to wait. Age, bad hip and being alone also illustrate Mark's vulnerable-guest cue. |
| 0034 | Refund | A man followed the guest and is watching the door. The guest is scared to walk away, supporting threat and fear of a person. |
| 0046 | Other | The host's brother threatened to smash the phone and remains on the stairs. |
| 0055 | Rebooking | A diabetic guest is pale and shaky, establishing a medical concern. |

Decision: use local, auditable text rules with an explicit uncertainty override. They are suitable for checking this fixture and similar wording. A broader language understanding system would require validation on unseen messages and languages. Request-only routing would miss all six safety tickets.

The policy contains five named safety conditions. Mark's broader vulnerability cue and the uncertain-safety route come from the supplied handoff. No separate discussion transcript was supplied. The policy references a 450-row open listings export, which is absent from the repo. Listing availability, the midnight incident commitment and remedy execution cannot be verified with these sources.
