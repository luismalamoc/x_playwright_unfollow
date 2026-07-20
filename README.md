# X (Twitter) Playwright Unfollow Bot

An adaptation of the Instagram bot for **X (Twitter)**. It unfollows **all** the
accounts you follow, **except** the ones you add to your trusted list
(`trusted_accounts.json`).

## Why is it different from the Instagram one?

1. **X detects automated logins.** That's why this bot does **not** type your username
   or password. It uses a **persistent context**: the first time you log in
   **manually** in the window the script opens, the session is saved in
   `x_user_data/`, and after that you're logged in directly.

Other than that, it behaves just like the Instagram one: if an account is **not** in
`trusted_accounts.json`, it gets unfollowed.

## Requirements

- Python 3.10 – 3.14 (uses Playwright ≥ 1.61 and `greenlet` ≥ 3.5.3, with wheels for 3.13/3.14)
- A stable connection

## Installation

```bash
cd x_playwright_unfollow
python3.14 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

## Configuration

- **`trusted_accounts.json`** → `@username` (without `@`) that are **never**
  unfollowed. Anything not listed here gets unfollowed.
  Copy the template: `cp trusted_accounts.json.example trusted_accounts.json`.

## Usage

```bash
python x_unfollow.py
```

The first time, the browser will open: **log in manually** and then press Enter
in the terminal. After that, the script will ask for confirmation: type **`YES`** to
start unfollowing (anything else cancels).

Options:

| Flag           | Description                                                        |
|----------------|--------------------------------------------------------------------|
| `--max N`      | Maximum unfollows per run (anti-ban). Default `50`.               |
| `--headless`   | No window. Only if you've logged in before.                       |

## Anti-ban recommendations

- Don't do hundreds of unfollows at once. The default `--max` (50) and the random
  pauses are there so X doesn't flag you as a bot. Run it several times with
  breaks in between.

## Disclaimer

Automating actions may go against X's Terms of Service and, in excess, may lead to
limitations on your account. Use it in moderation and at your own risk, only on your
own account.

## License

MIT.
