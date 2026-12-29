# Automated event pipeline

`Refresh Outdoor Events` runs every six hours and can also be started manually.

## Flow

1. Read enabled sources from `config/sources.json`.
2. Fetch each event-listing page independently.
3. Follow a bounded number of event-detail links and extract `schema.org/Event` JSON-LD.
4. Normalize dates, locations and source provenance.
5. Resolve known venues from `config/venues.json`; geocode only unresolved locations and cache the result.
6. Keep only events overlapping Today–Day 7.
7. Require outdoor or partially outdoor confidence and an IDSS-significant event type.
8. Reject points outside the authoritative NWS LIX CWA polygon.
9. Deduplicate across sources.
10. Merge the automated feed with `data/manual-events.json`, which acts as a curated safety net for major events and sources not yet automated.
11. Publish `web/data/events.json` and `web/data/build-metadata.json`.

Each source is isolated. A failed source is logged and the rest continue. If every enabled automated source fails, the job exits before overwriting the published dataset.

## Source onboarding

Prefer sources with event-detail pages containing `schema.org/Event` JSON-LD. Add the listing URL to `config/sources.json`. For a new source, start with a small `max_detail_pages`, manually inspect accepted events, then increase coverage.

Unknown indoor/outdoor events are excluded rather than guessed into the map.

### Multi-day events and organizer corrections

Automatic date lists are clipped to the current eight-day Central-time window;
event IDs still use the original start date. Date-only ends are inclusive;
timed intervals ending at midnight do not create a second all-day occurrence.
A source's continuous range does not establish daily opening hours or closures.

The manual safety net normally yields to duplicate automatic records. When an
organizer's actual daily schedule corrects a coarse series, a manual occurrence
may specify `replaces_automated` with the exact original `source_url` and
`start_date` (local YYYY-MM-DD). This suppresses that source's original series
while an applicable correction is in the display window. Use explicit per-day
records, omit closed dates, and preserve actual local start/end times. This
does not suppress the next year's series. The 2026–27 City Park correction is
based on the [organizer's hours and closures](https://celebrationintheoaks.com/).
New Orleans Eve's [official schedule](https://www.crescentcitycountdown.com/schedule.html)
provides the concert and midnight fireworks separately. The representative
riverfront park pin is based on the [park location](https://en.wikipedia.org/wiki/Woldenberg_Park_%28New_Orleans%29)
and [official venue address](https://audubonnatureinstitute.org/goldring-woldenberg-riverfront-park);
it is not a stage or fireworks launch location.


### Enhanced event-detail validation

Tourism-calendar index URLs (including nested paths ending in `/events/`)
are not individual event-detail pages. For enhanced HTML fallback parsing,
calendar query date ranges are not event dates; navigation, header and footer
text is excluded, and a venue or street address is required. A city in a
tourism office's footer is not a venue. Structured event records and dedicated
schedule adapters are not switched to this generic fallback requirement.
Previously published enhanced-source calendar-index records are not retained
on source failure. Valid seasonal and multi-day events are still clipped to the
display window rather than rejected by duration.
