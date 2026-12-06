// H8: the new field on /app/pages/new (and on each page's settings), placed after "Invites go to".
// The rest of the form is h2-add-a-page.jsx. Real control: <select name="calendar"> listing the account's connected calendars.
(
  <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
    <div style={{ color: '#111111', fontFamily: '"Inter", system-ui, sans-serif', fontSize: '14px', fontWeight: 600, lineHeight: '20px' }}>
      Meetings go in
    </div>
    <div style={{ alignItems: 'center', borderColor: '#111111', borderRadius: '12px', borderStyle: 'solid', borderWidth: '1.5px', display: 'flex', gap: '12px', height: '48px', paddingInline: '16px' }}>
      <div style={{ backgroundColor: '#B7651B', borderRadius: '999px', flexShrink: 0, height: '10px', width: '10px' }} />
      <div style={{ color: '#111111', flex: '1 1 0', fontFamily: '"Inter", system-ui, sans-serif', fontSize: '16px', lineHeight: '22px' }}>
        alex@harbourlabs.io <span style={{ color: '#6B6B66' }}>· Outlook</span>
      </div>
      <svg width="16" height="16" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6" fill="none" stroke="#6B6B66" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>
    </div>
    <div style={{ color: '#6B6B66', fontFamily: '"Inter", system-ui, sans-serif', fontSize: '13px', lineHeight: '18px' }}>
      Pick from the calendars you've connected, or connect a new one. Meetings booked on this link are added there. All your calendars still count as busy.
    </div>
  </div>
)
