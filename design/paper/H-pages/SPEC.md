# Several booking pages on one account

This is for every account, not one user. One login can run several booking pages, for example a personal page and one for each company. Each page has its own link, name, invite email and meeting types. All pages share one set of calendars and one set of hours.

Designs: Paper, page "H. Pages per company" (PNG and JSX files are in this folder).
- H1 Your pages
- H2 Add a page
- H3 Confirm this email
- H3b The confirm email
- H4 Page switcher
- H5 Meeting types for one page
- H6 Public page
- H7 Home: every booking link, each with its meeting types (added 2026-12-06 at the owner's request)
- H8 Add a page: "Invites go to" decides which calendar the meeting appears in

## Rules that must always hold

1. Each new page needs a confirmed email. It stays "Not live yet" until someone presses the link we sent to its "Invites go to" address. While a page is not live, its public link shows "This page isn't taking bookings yet" and offers no times.
2. Every calendar on the account counts as busy on every page. A booking on any page blocks that time on all the account's pages. This includes buffers and minimum notice.
3. Pages never reveal each other. A public page, its meeting types, the booking flow, the vote page and every email must not contain another page's name, link, meeting types or email address.
4. One namespace for links. A page link is unique across all accounts and all pages, and follows the same rules as today's handle (`LINK_NAME_RE`, the reserved names, and "taken" when it's in use).
5. Existing accounts keep working. On migration, each user becomes one account with one page, using their current handle, name and email. Their link and their meeting types are unchanged.
6. Invites come from hi@schrodingersmeeting.com with the page's display name. Examples: "Intro call with Harbour Labs" for the booker, "Intro call with Booker" for the host. Host-side emails go to the page's confirmed email. The "Private: X never sees your answer" line uses the page's name.
7. Meeting types belong to one page. The URL is `/<page link>/<type slug>`. The same slug can exist on two different pages. `/<page1>/<page2's slug>` must not book page 2's type.
8. Limits apply per page. The per-link-per-day limit counts per page. The per-IP limit stays per IP.
9. Home shows every page. `/app` lists every page on the account, live or not, as one card each (H7). The card shows the page name, its full link with "Open" and "Copy link", every meeting type on that page with its own link (`/<page link>/<slug>`) and "Copy link", and the line "Invites and meetings go to <email>". Below the cards is "Add another booking link", which goes to `/app/pages/new`. "Coming up" tags each meeting with its page name. A new page appears on Home straight away, without switching to it.
10. The page's email decides its calendar (H8). The app only reads free/busy and never writes events into calendars. A booking's .ics invite is emailed to the page's "Invites go to" address, so the meeting appears in whichever calendar owns that email: an MVRX page with romil@mvrxlabs.com puts its meetings in the MVRX calendar. The add form says this under "Invites go to". There is no separate calendar picker. Rule 2 is unchanged: every connected calendar still counts as busy on every page.
11. Replies reach the page owner (owner approved 2026-12-06). Mail is still sent from hi@schrodingersmeeting.com, but every email to a booker or guest about a meeting has `Reply-To:` set to that meeting's page email. This covers the invite, "still keen?", moved, cancelled and reminder emails. So a reply to an MVRX booking lands in romil@mvrxlabs.com. Emails to the host keep no Reply-To, or hi@. Code contract: `EmailSender.send(..., reply_to=None)` sets the header, and every sender subclass (SMTP, console) accepts it.

## Data model

The table called `user_pages` in the code means meeting types. To avoid mixing the two up, call the new thing a "profile" in the code and a "page" in the UI.
- `profiles`
  - `id`
  - `user_id`
  - `handle` (UNIQUE, shares the namespace with `users.handle`; or move all handles here)
  - `name`
  - `email`
  - `email_confirmed_at`
  - `color`
  - `created_at`
- `user_pages.profile_id` (meeting types point to a profile)
- `meetings.profile_id`
- `profile_confirm_codes`
  - `token`
  - `profile_id`
  - `email`
  - `expires_at` (24 hours)
  - `used_at`
- Session: `current_profile_id`. It defaults to the first profile.

## Routes (the e2e test uses these, so keep the names and fields)

- `GET /app/pages`: page heading "Your pages". Lists each page with its link, name, email, state ("Live" or "Not live yet"), "Copy link" and "Resend".
- `GET /app/pages/new`: form with inputs `name`, `handle` and `email`, a live availability check on `handle`, and the button "Create page".
- `POST /app/pages/new`:
  - On error, it shows the form again with "That link is taken" or "You can't use that link".
  - On success, it emails a confirm link and shows H3: "Check <email>" plus "Not live yet".
- `GET /pages/confirm/<token>`: shows a "Confirm" button. Don't confirm on GET, because mail scanners open links.
- `POST /pages/confirm/<token>`: the page goes live and shows "… is live".
- `GET /app/use/<handle>`: switches the page you're editing (it must be one of your own pages), then redirects back. The H4 switcher links here.
- `/app/types`: shows and adds meeting types for the current page only. The heading area names the page.
- `GET /app`: Home. One card per page, in the order of `/app/pages`. Each card has the page link, its meeting types and links, and its "Invites and meetings go to <email>" line (rule 9).
- `/<handle>`: the public page for any page. Before confirmation it shows "This page isn't taking bookings yet".

## Edge cases

- Removing a page:
  - Its link stops taking bookings.
  - Meetings already booked keep working: their votes, reminders and calendar invites still go through.
  - The account's first page can't be removed while it's the only one.
- Changing a page's email sets it back to "Not live yet" until the new address is confirmed. The old address keeps working until then.
- Limits:
  - At most 10 pages per account, to stop people squatting on links.
  - At most 3 confirm emails per page per hour.
- Bank holidays stay per account. They block every page.

## The e2e checks (section P of the schrodinger-e2e test)

These run on a brand-new account each time.
1. `/app/pages` lists the existing link.
2. Your own link, `app`, and (on live) another account's link are all refused.
3. A new page shows "Not live yet", and its public link isn't taking bookings.
4. The confirm email arrives at the page's email. The link asks for a press, and then the page goes live.
5. After switching to page 2, meeting types show only page 2's. A type added there shows on page 2's public page and not on page 1's.
6. Page 2's public page contains neither page 1's name nor its link, and the reverse is also true. Page 2's slug under page 1's link isn't bookable.
7. A booking on page 2 removes the same time from page 1.
8. Page 2's host invite goes to page 2's email. The booker's invite shows page 2's name and never page 1's.
9. `/app` (Home) shows both pages' links. Each link appears with its own meeting types: page 1's "Board call" is next to page 1's link, and page 2's "Pitch" is next to page 2's link. A page that isn't live yet is still listed.
10. Page 2's invite (with its .ics) goes to page 2's email, which is check 8.
11. (local) The booker's invite on page 2 has Reply-To = page 2's email. On page 1 it is the host's email.
