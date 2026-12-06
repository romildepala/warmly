// H8: /app/pages/new is h2-add-a-page.jsx with one change, the help text under "Invites go to".
// There is no calendar picker: the app only reads free/busy, so the meeting appears in whichever
// calendar owns the "Invites go to" address (the .ics invite is emailed there).
(
  <div style={{ color: '#6B6B66', fontFamily: '"Inter", system-ui, sans-serif', fontSize: '13px', lineHeight: '18px' }}>
    Meetings booked on this page land in this address's calendar: the invite is sent here, so it shows up in whichever calendar owns this email. Your “Still keen?” links arrive here too. We'll send a link to confirm it's yours.
  </div>
)
