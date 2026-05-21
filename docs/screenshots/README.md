# Screenshots

These four images are referenced by the project README. To capture them yourself
once your dashboard is populated:

| Filename | What to capture | Suggested action |
| --- | --- | --- |
| `01-dashboard.png` | Dashboard top — KPIs, category strip, charts | Boot the app, **Audit Log → Load demo data**, switch to **Dashboard**, capture viewport |
| `02-transactions.png` | Transactions register | Click **Transactions** in the sidebar, capture viewport |
| `03-feed-breakdown.png` | Live feed + category breakdown | On **Dashboard**, scroll down past Trends & Highlights, capture viewport |
| `04-chat.png` | Finance chat | Click **Finance Chat**, click any suggested starter so a message exchange is visible, capture viewport |

## Quick capture (macOS)

```bash
# Cmd-Shift-4 then Space gives you the window-picker.
# Click the Chrome window, the PNG drops on your Desktop.
mv ~/Desktop/Screenshot*.png docs/screenshots/01-dashboard.png
# repeat for each
```

## Quick capture (Linux)

```bash
# gnome-screenshot is interactive — pick the window
gnome-screenshot -w -f docs/screenshots/01-dashboard.png
```

## Quick capture (Windows)

`Win+Shift+S` → save to `docs/screenshots/01-dashboard.png`.

## Tip

For consistent screenshot sizing, set your Chrome window to **1440 × 900** before
capturing. The dashboard is designed to render cleanly at that size.
