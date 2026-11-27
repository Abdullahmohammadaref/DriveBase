# Who may open /admin and /rosetta

Since 27 Nov 2026 nginx closes the Django admin (`/admin`) and the translation pages (`/rosetta`)
to the internet. Everyone gets "403 Forbidden" there.

To open them for your own internet address:

1. Find your address, for example on <https://ifconfig.me>.
2. On the server, create a file in this folder, for example `my-ip.conf`, with one line per address:

   ```
   allow 203.0.113.7;
   ```

3. Restart nginx: `cd /home/ubuntu/drivebase && docker compose restart nginx`

Files ending in `.conf` here are ignored by git, so the deploy (`git reset --hard`) keeps them.
Delete the file and restart nginx to close the pages again.
