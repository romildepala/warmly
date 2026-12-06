// End-to-end test of the live site, one stage at a time, screenshotting every step.
//
// Stages (run in order; the sign-in and vote links come from the real emails):
//   node e2e/live_test.js signup  <outdir> <host-email>
//   node e2e/live_test.js host    <outdir> <sign-in-link> <calendar-ics-url>   (HOST_TZ=America/New_York to test another zone)
//   node e2e/live_test.js book    <outdir> <guest-email>
//   node e2e/live_test.js vote    <outdir> <vote-link> <yes|dont_mind|no> <tag>
//   node e2e/live_test.js email   <outdir> <html-file> <tag>      (screenshot a saved email)
//   node e2e/live_test.js check   <outdir> <path> <tag> [text ...]  (signed-in host page must contain each text)
//   node e2e/live_test.js report  <outdir>                         (index.html of every shot)
//   GUESTS="a@x.com, b@x.com" on the book stage adds guests; EXPECT="text|text" on vote checks the page after voting.
//
// Each stage records a video and writes NN-name.png plus a line in steps.jsonl
// ("ok" true/false + what was checked). State (cookies, handle) lives in <outdir>.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const BASE = process.env.BASE || 'https://schrodingersmeeting.com';
const [stage, out, ...args] = process.argv.slice(2);
if (!stage || !out) { console.error('usage: see top of file'); process.exit(2); }
fs.mkdirSync(out, { recursive: true });
const statePath = path.join(out, 'state.json');
const metaPath = path.join(out, 'meta.json');
const meta = fs.existsSync(metaPath) ? JSON.parse(fs.readFileSync(metaPath)) : {};
const saveMeta = () => fs.writeFileSync(metaPath, JSON.stringify(meta, null, 2));
let n = fs.existsSync(path.join(out, 'steps.jsonl'))
  ? fs.readFileSync(path.join(out, 'steps.jsonl'), 'utf8').trim().split('\n').filter(Boolean).length : 0;
let failed = 0;

async function shot(page, name, checks = []) {
  n += 1;
  const file = `${String(n).padStart(2, '0')}-${name}.png`;
  await page.waitForLoadState('networkidle').catch(() => {});
  await page.screenshot({ path: path.join(out, file), fullPage: true });
  const status = (await page.evaluate(() => document.title)) || '';
  const results = [];
  for (const [label, fn] of checks) {
    let ok = false;
    try { ok = !!(await fn()); } catch (e) { ok = false; }
    results.push({ label, ok });
    if (!ok) failed += 1;
  }
  const rec = { n, stage, name, file, url: page.url(), title: status, checks: results,
                ok: results.every(r => r.ok), at: new Date().toISOString() };
  fs.appendFileSync(path.join(out, 'steps.jsonl'), JSON.stringify(rec) + '\n');
  console.log(`${rec.ok ? 'PASS' : 'FAIL'} ${file} ${results.filter(r => !r.ok).map(r => r.label).join('; ')}`);
}
const has = (page, text) => async () => (await page.content()).includes(text);
const noError = page => ['no server error', async () => !(await page.content()).includes('Internal Server Error')];

(async () => {
  const browser = await chromium.launch();
  const ctxOpts = { viewport: { width: 1280, height: 860 }, recordVideo: { dir: path.join(out, 'video') } };
  if (fs.existsSync(statePath) && stage !== 'signup' && stage !== 'book') ctxOpts.storageState = statePath;
  const ctx = await browser.newContext(ctxOpts);
  const page = await ctx.newPage();
  page.setDefaultTimeout(20000);
  try {
    if (stage === 'signup') {
      const [email] = args; meta.host_email = email; saveMeta();
      await page.goto(BASE + '/');
      await shot(page, 'home', [['headline shows', has(page, 'Meetings that only happen')], noError(page)]);
      await page.goto(BASE + '/login');
      await shot(page, 'login', [['email box', () => page.locator('input[name=email]').count()]]);
      await page.fill('input[name=email]', email);
      await page.click('text=Email me a sign-in link');
      await shot(page, 'check-email', [['says check your email', has(page, 'Check your email')], noError(page)]);
    }
    if (stage === 'host') {
      const [link, ics] = args;
      await page.goto(link);
      await shot(page, 'signin-landing', [['has Continue', () => page.locator('button:has-text("Continue")').count()]]);
      await page.click('button:has-text("Continue")');
      await page.waitForLoadState('networkidle');
      await shot(page, 'welcome', [['welcome step 1', has(page, 'Step 1 of 2')], noError(page)]);
      const handle = 'e2e' + Date.now().toString(36);
      meta.handle = handle; saveMeta();
      await page.fill('input[name=name]', 'Test Host');
      await page.fill('input[name=handle]', handle);
      if (process.env.HOST_TZ) await page.selectOption('select[name=timezone]', process.env.HOST_TZ);
      meta.host_tz = process.env.HOST_TZ || ''; saveMeta();
      await page.waitForTimeout(800);
      await shot(page, 'welcome-filled', [['link check says free', has(page, 'is free')],
                                          ['shows real address, not /b/', async () => !(await page.content()).includes('/b/' + handle)]]);
      await page.click('text=Create my page');
      await page.waitForLoadState('networkidle');
      await shot(page, 'calendars-empty', [['step 2 shown', has(page, 'Step 2 of 2')],
                                           ['Outlook button', has(page, '/auth/microsoft')],
                                           ['Google button', has(page, '/auth/google')], noError(page)]);
      await page.click('summary:has-text("Paste its link")');
      await page.fill('input[name=url]', ics);
      await page.fill('input[name=label]', 'Test holidays');
      await page.click('text=Add calendar');
      await page.waitForLoadState('networkidle');
      await shot(page, 'calendars-connected', [['connected banner', has(page, 'is connected')],
                                               ['row shows Connected', has(page, 'Connected')], noError(page)]);
      await page.goto(BASE + '/app');
      await shot(page, 'dashboard', [['greeting', has(page, 'Test')], ['booking link card', has(page, 'Your booking link')], noError(page)]);
      await page.goto(BASE + '/app/types');
      await shot(page, 'meeting-types', [['two starter types', has(page, 'Quick chat')], noError(page)]);
      await page.goto(BASE + '/app/settings');
      await shot(page, 'hours', [['hours form', () => page.locator('input[name=start]').count()], noError(page)]);
      await page.click('summary.acct, details.acct > summary').catch(() => {});
      await shot(page, 'account-menu', [['sign out visible', has(page, 'Sign out')]]);
      await ctx.storageState({ path: statePath });
    }
    if (stage === 'book') {
      const [guest] = args; meta.guest_email = guest; saveMeta();
      await page.goto(`${BASE}/${meta.handle}`);
      await shot(page, 'public-page', [['lists Quick chat', has(page, 'Quick chat')],
                                       ['host email hidden', async () => !(await page.content()).includes(meta.host_email)], noError(page)]);
      await page.click('text=Quick chat');
      await page.waitForLoadState('networkidle');
      await shot(page, 'booking-calendar', [['has open days', () => page.locator('button.day.open').count()], noError(page)]);
      await page.locator('button.day.open').first().click();
      const picked = (await page.locator('.slot button').first().innerText()).trim();
      await page.locator('.slot button').first().click();
      await shot(page, 'slot-picked', [['Next button shows', () => page.locator('.slot a').first().isVisible()]]);
      await page.locator('.slot a').first().click();
      await page.waitForLoadState('networkidle');
      await shot(page, 'booking-form', [['form shows', () => page.locator('input[name=email]').count()],
                                        ['details show the time picked (' + picked + ')', has(page, picked + ' to')], noError(page)]);
      meta.picked = picked; saveMeta();
      await page.fill('input[name=name]', 'Test Guest');
      await page.fill('input[name=email]', guest);
      if (process.env.GUESTS) {
        await page.click('summary:has-text("Add guests")');
        await page.fill('textarea[name=guests]', process.env.GUESTS);
        meta.guests = process.env.GUESTS; saveMeta();
        await shot(page, 'guests-added', [['guest box filled', async () => (await page.inputValue('textarea[name=guests]')).length > 0]]);
      }
      await page.click('#go');
      await page.waitForLoadState('networkidle');
      await shot(page, 'booked', [['says Booked', has(page, 'Booked')], noError(page)]);
      meta.booked_at = new Date().toISOString(); saveMeta();
    }
    if (stage === 'vote') {
      const [link, choice, tag] = args;
      const label = { yes: 'Yes', dont_mind: 'Don’t mind', no: 'No' }[choice];
      await page.goto(link.split('?')[0]);
      await shot(page, `vote-${tag}`, [['asks still keen', has(page, 'Still keen to meet?')],
                                       ['shows the booked time' + (meta.picked ? ' (' + meta.picked + ')' : ''),
                                        meta.picked ? has(page, meta.picked) : async () => true], noError(page)]);
      await page.locator(`form button:has-text("${label}")`).first().click();
      await page.waitForLoadState('networkidle');
      const after = choice === 'no' ? [['shows off', has(page, 'This one')]] : [['saved banner', has(page, 'ds-banner')]];
      const expect = (process.env.EXPECT || '').split('|').filter(Boolean).map(t => ['shows: ' + t, has(page, t)]);
      await shot(page, `voted-${choice}-${tag}`, [...after, ...expect, noError(page)]);
    }
    if (stage === 'check') {
      const [p, tag, ...texts] = args;
      await page.goto(BASE + p);
      await shot(page, `check-${tag}`, [...texts.map(t => ['shows: ' + t, has(page, t)]), noError(page)]);
    }
    if (stage === 'email') {
      const [file, tag] = args;
      await page.setViewportSize({ width: 640, height: 900 });
      await page.goto('file://' + path.resolve(file));
      await shot(page, `email-${tag}`, [['has a heading', () => page.locator('h1, h2, td').count()]]);
    }
    if (stage === 'report') {
      const steps = fs.readFileSync(path.join(out, 'steps.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
      const rows = steps.map(s => `<section class="${s.ok ? 'ok' : 'bad'}"><h2>${s.n}. ${s.stage} · ${s.name} ` +
        `<span>${s.ok ? 'PASS' : 'FAIL'}</span></h2><p>${s.checks.map(c => (c.ok ? '✓ ' : '✗ ') + c.label).join('<br>')}</p>` +
        `<img src="${s.file}" loading="lazy"></section>`).join('\n');
      const pass = steps.filter(s => s.ok).length;
      fs.writeFileSync(path.join(out, 'index.html'), `<!doctype html><meta charset=utf-8><title>Live test</title>
<style>body{font:15px system-ui;margin:24px;background:#F6F6F4;color:#111}section{background:#fff;border-radius:14px;padding:16px;margin:0 0 20px;border:2px solid #E5E5E1}
.bad{border-color:#c0392b}.ok h2 span{color:#0F7B5F}.bad h2 span{color:#c0392b}img{max-width:100%;border:1px solid #E5E5E1;border-radius:8px}</style>
<h1>Live test: ${pass}/${steps.length} steps passed</h1>${rows}`);
      console.log(`report: ${pass}/${steps.length} passed`);
      await ctx.close(); await browser.close(); return;
    }
  } catch (e) {
    await shot(page, `crash-${stage}`, [['stage finished: ' + String(e.message).split('\n')[0].slice(0, 160), () => false]]);
  }
  await ctx.close();
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
