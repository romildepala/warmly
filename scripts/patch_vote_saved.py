"""One-off patch for the Replit copy of app.py: after voting, say "Saved";
when someone arrives from an email button, tell them to tap to confirm."""
import re, sys
p = "app.py"
s = open(p, encoding="utf-8").read()
if "class=saved" in s:
    print("already patched"); sys.exit(0)

def rep(old, new):
    global s
    assert s.count(old) == 1, f"not found once: {old[:60]!r}"
    s = s.replace(old, new)

rep(' .card{{border:1px solid #eee;border-radius:12px;padding:16px;margin-top:14px}}\n',
    ' .card{{border:1px solid #eee;border-radius:12px;padding:16px;margin-top:14px}}\n'
    ' .saved{{background:#E1F5EE;color:#085041;border-radius:8px;padding:10px 14px;margin:12px 0 4px;font-size:15px}}\n'
    ' .hint{{background:#FFF6E0;color:#6b4e00;border-radius:8px;padding:10px 14px;margin:12px 0 4px;font-size:15px}}\n')

rep('def vote_page(token: str, choice: str = ""):',
    'def vote_page(token: str, choice: str = "", saved: str = ""):')

rep('    current = choice if choice in gate.VALID else (p["vote"] or "")\n',
    '    current = saved if saved in gate.VALID else (choice if choice in gate.VALID else (p["vote"] or ""))\n'
    '    _labels = {"yes": "Yes", "dont_mind": "Don\\u2019t mind", "no": "No"}\n'
    '    if saved in gate.VALID and p["vote"] == saved:\n'
    '        banner = (f\'<div class=saved>&#10003; Saved. Your answer: <b>{_labels[saved]}</b>. \'\n'
    '                  \'You can change it anytime before it starts.</div>\')\n'
    '    elif choice in gate.VALID and p["vote"] != choice:\n'
    '        banner = f\'<div class=hint>Tap <b>{_labels[choice]}</b> below to confirm your answer.</div>\'\n'
    '    else:\n'
    '        banner = ""\n')

rep('    <div class=opts>{opt(',
    '    {banner}<div class=opts>{opt(')

rep('    return RedirectResponse(f"/v/{token}?choice={choice}", status_code=303)',
    '    return RedirectResponse(f"/v/{token}?saved={choice}", status_code=303)')

open(p, "w", encoding="utf-8").write(s)
print("patched")
