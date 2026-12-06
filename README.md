# Shopee Scheduled Assistant (Human-confirmed)

A Box/Linux helper for preparing Shopee product pages on a schedule.

## Features
- Asia/Taipei schedule with a 250 ms polling interval.
- Persistent Chrome profile for a manually signed-in Shopee session.
- Validates Shopee Taiwan HTTPS URLs, job names, variant keyword lists and price ceilings.
- Persistent run-state file prevents duplicate launches after restarts.
- Recovers jobs that are up to 120 seconds late; records older missed jobs instead of opening stale pages.
- Dry-run mode and unit tests.
- Logs to `assistant.log`; state is stored in `run_state.json`.

## Run
```bash
cd /workspace/shopee_assistant
python3 app.py --check
python3 app.py --test
python3 -m unittest -v
python3 app.py
```

## Important limitations
The scheduler only opens product pages. It does not yet reliably inspect live Shopee variants, sale prices, stock, seller identity, or shipping/checkout state. The configured variant keywords and maximum prices are safety criteria for a future verification stage, not automated purchase instructions.

The user must manually confirm product, variant, seller, shipping, final price, order submission and payment. This tool does not bypass CAPTCHA, queues, rate limits or anti-bot protections. It does not submit orders or payments.

The Box must be running and the desktop session available at the scheduled time. Autostart is not an always-on cloud scheduler.