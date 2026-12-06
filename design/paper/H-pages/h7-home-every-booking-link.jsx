// H7: /app (Home). Main column lists EVERY page of the account (live or not), each as one card,
// then the dashed "Add another booking link" card. Side column: "Coming up", each meeting tagged with its page.
// One card is shown; repeat it per page (page colour on the 44px square, page name, link, its meeting types).
const Inter = '"Inter", system-ui, sans-serif';
const PageCard = ({ initial, colour, name, link, types, calendar, email }) => (
  <div style={{ backgroundColor: '#FFFFFF', border: '1px solid #E5E5E1', borderRadius: '20px', boxShadow: '#1111110A 0px 1px 2px', display: 'flex', flexDirection: 'column' }}>
    <div style={{ alignItems: 'center', display: 'flex', gap: '16px', padding: '22px 24px 18px' }}>
      <div style={{ alignItems: 'center', backgroundColor: colour, borderRadius: '12px', display: 'flex', flexShrink: 0, height: '44px', justifyContent: 'center', width: '44px' }}>
        <div style={{ color: '#FFFFFF', fontFamily: Inter, fontSize: '17px', fontWeight: 600, lineHeight: '22px' }}>{initial}</div>
      </div>
      <div style={{ display: 'flex', flex: '1 1 0', flexDirection: 'column', gap: '2px' }}>
        <div style={{ color: '#6B6B66', fontFamily: Inter, fontSize: '13px', lineHeight: '18px' }}>{name}</div>
        <div style={{ color: '#111111', fontFamily: Inter, fontSize: '20px', fontWeight: 600, letterSpacing: '-0.01em', lineHeight: '26px' }}>schrodingersmeeting.com/{link}</div>
      </div>
      <div style={{ display: 'flex', flexShrink: 0, gap: '8px' }}>
        <a style={{ border: '1px solid #DADAD5', borderRadius: '12px', padding: '9px 16px', color: '#111111', fontFamily: Inter, fontSize: '14px', fontWeight: 500, lineHeight: '20px' }}>Open</a>
        <button style={{ backgroundColor: '#0F7B5F', borderRadius: '12px', padding: '9px 16px', color: '#FFFFFF', fontFamily: Inter, fontSize: '14px', fontWeight: 600, lineHeight: '20px' }}>Copy link</button>
      </div>
    </div>
    <div style={{ borderTop: '1px solid #EFEFEB', display: 'flex', flexDirection: 'column', padding: '6px 24px' }}>
      {types.map(([title, mins, slug], i) => (
        <div key={slug} style={{ alignItems: 'center', borderBottom: i < types.length - 1 ? '1px solid #F2F2EF' : 'none', display: 'flex', gap: '12px', padding: '10px 0' }}>
          <div style={{ color: '#111111', flexShrink: 0, fontFamily: Inter, fontSize: '15px', fontWeight: 600, lineHeight: '22px', width: '160px' }}>{title}</div>
          <div style={{ color: '#6B6B66', flexShrink: 0, fontFamily: Inter, fontSize: '14px', lineHeight: '20px', width: '64px' }}>{mins} min</div>
          <div style={{ color: '#6B6B66', flex: '1 1 0', fontFamily: Inter, fontSize: '14px', lineHeight: '20px' }}>/{link}/{slug}</div>
          <div style={{ display: 'flex', flexShrink: 0, justifyContent: 'end', width: '96px' }}>
            <button style={{ color: '#0F7B5F', fontFamily: Inter, fontSize: '14px', fontWeight: 500, lineHeight: '20px' }}>Copy link</button>
          </div>
        </div>
      ))}
    </div>
    <div style={{ alignItems: 'center', backgroundColor: '#FAFAF8', borderRadius: '0 0 20px 20px', borderTop: '1px solid #EFEFEB', display: 'flex', gap: '8px', padding: '14px 24px' }}>
      <svg width="16" height="16" viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="2" fill="none" stroke="#6B6B66" strokeWidth="2" /><path d="M16 3v4M8 3v4M3 10h18" fill="none" stroke="#6B6B66" strokeWidth="2" strokeLinecap="round" /></svg>
      <div style={{ color: '#3D3D3A', flex: '1 1 0', fontFamily: Inter, fontSize: '14px', lineHeight: '20px' }}>
        Meetings go in <span style={{ color: '#111111', fontWeight: 600 }}>{calendar}</span> · invites to {email}
      </div>
      <a style={{ color: '#111111', fontFamily: Inter, fontSize: '14px', fontWeight: 500, lineHeight: '20px', textDecoration: 'underline' }}>Meeting types</a>
    </div>
  </div>
);
// Example used in the PNG:
// <PageCard initial="A" colour="#111111" name="Alex Morgan · personal" link="alex" types={[['Quick chat',15,'quick'],['Coffee',45,'coffee']]} calendar="alex.morgan@gmail.com" email="alex.morgan@gmail.com" />
// <PageCard initial="B" colour="#2B4BB5" name="Brightline Ventures" link="brightline" types={[['Pitch',30,'pitch'],['Portfolio check-in',20,'checkin']]} calendar="alex@brightline.vc" email="alex@brightline.vc" />
// <PageCard initial="H" colour="#B7651B" name="Harbour Labs" link="harbour" types={[['Intro call',30,'intro'],['Demo',60,'demo']]} calendar="alex@harbourlabs.io (Outlook)" email="alex@harbourlabs.io" />
// A page that is "Not live yet" keeps its card but shows the amber "Not live yet" pill and "Resend" in place of Copy link (see h1).
const AddCard = () => (
  <div style={{ alignItems: 'center', border: '1.5px dashed #CFCFC9', borderRadius: '20px', display: 'flex', gap: '16px', padding: '22px 24px' }}>
    <div style={{ alignItems: 'center', backgroundColor: '#EEF5F1', borderRadius: '12px', display: 'flex', flexShrink: 0, height: '44px', justifyContent: 'center', width: '44px', color: '#0F7B5F', fontSize: '24px' }}>+</div>
    <div style={{ display: 'flex', flex: '1 1 0', flexDirection: 'column', gap: '2px' }}>
      <div style={{ color: '#111111', fontFamily: Inter, fontSize: '16px', fontWeight: 600, lineHeight: '22px' }}>Add another booking link</div>
      <div style={{ color: '#6B6B66', fontFamily: Inter, fontSize: '14px', lineHeight: '20px' }}>For another company or calendar. Pick its link, which calendar it books into, and its meeting types.</div>
    </div>
    <a href="/app/pages/new" style={{ backgroundColor: '#111111', borderRadius: '12px', padding: '9px 16px', color: '#FFFFFF', fontFamily: Inter, fontSize: '14px', fontWeight: 600, lineHeight: '20px' }}>Add a link</a>
  </div>
);
// Layout: content row, padding 32px 80px 0, gap 48px. Main column flex 1, gap 20px:
//   h1 "Good afternoon, <first name>" 44/50 700 -0.02em; sub 16/24 #6B6B66
//   "Your booking links. Each one has its own meeting types and puts meetings in its own calendar."
//   PageCard × every page, then AddCard.
// Side column 300px, paddingTop 96px: "Coming up" 17/24 600; each meeting card shows "<day, time> · <page name>" in the page colour.
