# BZ Alert

Push notification service using Pushover. Deploy to Railway.

## Environment Variables

Set these in Railway:

- `PUSHOVER_USER_KEY` - Your Pushover user key
- `PUSHOVER_API_TOKEN` - Your Pushover app API token (create at https://pushover.net/apps/build)

## Endpoints

- `GET /` - Health check
- `POST /alert` - Send alert with JSON body:
  ```json
  {
    "message": "Alert message",
    "title": "Alert Title",
    "priority": 2,
    "sound": "siren"
  }
  ```
- `POST /test` - Send test notification (high priority, not emergency)

## Priority Levels

- `-2` - Lowest (no notification)
- `-1` - Low (quiet)
- `0` - Normal
- `1` - High (bypass quiet hours)
- `2` - Emergency (repeat until acknowledged)

## Deploy to Railway

1. Create app at https://pushover.net/apps/build
2. Push this repo to GitHub
3. Connect to Railway
4. Set environment variables
5. Deploy
