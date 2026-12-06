# Demo run sheet

Working doc, not part of the contract. A ~6-minute live demo of the core loop on two phones:
**an event fills up, the host splits its cost, a debtor pays by scanning a VietQR, and taps Đã trả.**

Assumed audience: the circle itself (the people who will use it). For an outside audience, shorten scenes 1-2
and keep 6-7 (how access works) instead.

## Depends on

- **SPEC v0.18 groups in production** (merged in PR #8): the demo is its own invite tree on
  `https://snc.sarl`, invisible to real members. Until that is deployed, production's `create-root` refuses a
  second root, so rehearse locally only.
- **Real-app VietQR check** (NEXT_ITERATION acceptance): at least the banking app used on stage has scanned a
  generated code and prefilled bank, account, amount and memo.

## Cast

| Phone | Who | Signs in with |
|---|---|---|
| A (presenter) | demo root, e.g. "Bang", host and creditor | root email + demo password |
| B (hand to a volunteer, or second hand) | **Lan**, a member who owes money | `<inbox-local>+<run>-lan@<domain>` + same password |

Phone B also has a **banking app** signed in (the scan scene). Mirror phone A or B to the screen as each scene
needs; set both to 360 px-ish width, brightness up, notifications off.

## Seeded state (`deploy/demo/seed_demo.py`)

- Tree: root → Lan (→ Mai, Đức), Minh (→ Hà), Tuấn (→ Phong, **cut** by Tuấn), Quân (peer invite by Minh). One
  pending invite.
- **Cầu lông tối thứ 3**: weekly series, next 4 Tuesdays 19:00, capacity 8; next one has 6/8 going (Lan not in).
- **Last Tuesday**, billed: *Sân + cầu* 540,000 ₫, equal by units, 7 units → 77,000 ₫ per unit; Minh (+1) pays
  155,000 ₫ (he gets the one leftover 1,000 ₫, largest remainder). Minh and Hà paid; **Lan, Đức, Quân owe**.
- *Cầu lông giao lưu*, **2 h before seeding, not billed**: Bang, Lan +1, Mai, Tuấn (5 units). This is the live
  bill. Home lists only the last 24 h of past events, so **seed on demo day**, at most ~20 h before.
- *Lẩu sau cầu*, exact split, settled (Mai's share marked paid by the creditor, cash: C3). Shows under "show settled".
- Football (Minh, +4 days, 8/14), a cancelled run (Tuấn).
- Root's receiving account = the real one passed to the script, so every VietQR in the demo is scannable.

Bill numbers are one global sequence (SPEC v0.18), so the live bill's memo is `SNC B<n> LAN` with whatever
`n` comes next.

## Prep

1. Day before. Operator: create the demo root (after F10 is deployed):
   `fly ssh console -a snc-sarl -C 'python -m snc.admin create-root <root-email> "Bang"'`
2. Phone A: sign in at https://snc.sarl with that email (OTP), then **Me → set password** (A8).
3. **Demo day**, 2-20 h before: seed from a laptop (the password comes from the environment, never a flag):
   ```bash
   read -rs SNC_DEMO_PASSWORD && export SNC_DEMO_PASSWORD
   uv run deploy/demo/seed_demo.py --base https://snc.sarl --root-email <root-email> \
     --inbox <you@gmail.com> --run demo1 \
     --bank-bin <BIN> --account-no <account> --account-name '<NAME AS AT THE BANK>'
   ```
   It refuses to run on a tree that already has members. A re-seed needs a new root and a new `--run` tag.
   Its signups count toward the per-IP sign-in limit (9 of 60 per 15 min).
4. Phone B: sign in as Lan (password). Both phones: **Add to Home Screen**, open the app from the icon.
5. Rehearse the run sheet once on the seeded data **without** the destructive steps (don't tap Đã trả, don't
   create the bill), or rehearse on a second demo root (`--run demo1r`).
6. Backup: screen-record one full rehearsal on both phones. If anything breaks live, play it.

## Run sheet

| # | Time | Phone | Do | Say / point at |
|---|---|---|---|---|
| 1 | 0:30 | B | Home | "What I owe" card (77,000 ₫ to Bang), month calendar, next Tuesday's badminton. Everything frequent is on one screen. |
| 2 | 0:30 | B | Tap Tuesday's badminton → **Tham gia** → guest stepper +1 | One tap to join; +N for a friend. Now 8/8: the next person goes to the waitlist automatically. |
| 3 | 1:00 | A | Home → *Cầu lông giao lưu* (recent) → **Tạo hoá đơn** → total 300.000 → **Tạo** | Prefilled from who went, guests counted as units (Lan +1 = 2 units). Live preview: 60,000 ₫ a unit, Lan 120,000 ₫. Rounded to 1,000 ₫, nothing lost. |
| 4 | 1:30 | B | Home (now owes 197,000 ₫) → the new bill → VietQR → banking app → **Scan** | The app fills bank, account, amount and memo `SNC B<n> LAN` by itself. **Cancel before confirming.** Back in SNC: **Đã trả**. |
| 5 | 0:45 | A | Open the bill | Lan shows paid, history says who marked it and when. **Nhắc** → share text listing Mai and Tuấn, ready for Zalo. |
| 6 | 0:45 | A | *(optional)* Tuesday event → edit → **Buổi này và các buổi sau** → 19:30 | One edit moves the rest of the series; past sessions stay as they were. |
| 7 | 0:30 | A | *(optional)* Me → member tree | Invite tree: Quân sits beside Minh (peer invite), Phong was cut by Tuấn, who manages him. No admin panel: whoever invited you can help you. |

Close: "Two taps for anything you do weekly; money goes bank-to-bank; no app to install."

## If something goes wrong

- Banking app won't scan or prefills wrong → show the copyable account/amount/memo fields under the QR and move on;
  note the bank for the VietQR acceptance check.
- 401 / signed out mid-demo → the app goes to login and comes back to the same page; sign in with the password.
- Network down → play the recording.

## After

Nothing to clean up: the demo tree stays invisible to real members, and there is no group deletion (SPEC v0.18
§8). Its sessions expire on their own. Seeded members have plus-addresses of the presenter's inbox, so no mail
reaches anyone else.
