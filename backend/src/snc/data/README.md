# Data files

- `common_passwords.txt`: SecLists `Passwords/Common-Credentials/10k-most-common.txt`
  (https://github.com/danielmiessler/SecLists, MIT), fetched 2026-12-05. Used by
  `snc.passwords.is_common` (SPEC §4, NIST SP 800-63B blocklist).
- `banks.json`: NAPAS bank list for VietQR (SPEC §4 *VietQR*), from `https://api.vietqr.io/v2/banks`,
  fetched 2026-12-06, keeping only `transferSupported = 1` (48 of 76) and mapping
  `bin`/`code`/`shortName`/`name` → `bin`/`code`/`short_name`/`name`. Refreshed by hand (re-run the
  same filter, update the date here and in the file); never fetched at runtime. Used by `snc.banks`.
