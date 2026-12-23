# Deploy Hearth in a Proxmox LXC container

This guide assumes a Debian-based unprivileged container with a LAN address. Hearth is a LAN-only app without login protection; do not port-forward it or expose it to the public internet.

## 1. Install Python and prepare SSH

In the Proxmox container console, log in as root and run:

```sh
apt update
apt install -y python3 sudo
adduser dashboard-deploy
usermod -aG sudo dashboard-deploy
```

For your own container, confirm SSH is running before copying files. `adduser` prompts you to set a password for `dashboard-deploy`; enter it in the Proxmox console and keep it private. This account will be used for SSH and `sudo`; leave root SSH login disabled. If deploying to another container without SSH, install `openssh-server` and enable the `ssh` service.

## 2. Copy the project from the Mac

In Terminal on the Mac, run:

```sh
scp -r $HOME/projects/home-dashboard dashboard-deploy@192.0.2.10:/home/dashboard-deploy/home-dashboard
```

Enter the `dashboard-deploy` password in the Terminal prompt. Do not put it in chat. If you are copying to a different container, replace `192.0.2.10` with your container address.

The copied `data/dashboard.sqlite3` preserves local settings, events, and reminders. To start fresh, remove the `data` directory from the copy before starting Hearth. The OAuth token file is only present after Google Calendar has been connected.

## 3. Install and start the service

From the Mac Terminal, run:

```sh
ssh -t dashboard-deploy@192.0.2.10 'sudo mv /home/dashboard-deploy/home-dashboard /opt/hearth && sudo sh /opt/hearth/deploy/install-service.sh'
```

Enter the `dashboard-deploy` password at the SSH prompt and again if `sudo` asks. The script creates a separate `hearth` service account, keeps writable database/token files in `/var/lib/hearth`, and enables the service at boot.

Open `http://192.0.2.10:5000` from a device on the trusted home network, replacing the example address with your container address. If it does not load, check `systemctl status hearth` in the container and the Proxmox/container firewall rules.

## Update an existing install

For changes to the dashboard UI, settings API, or themes, copy the current app files from the Mac and restart the service. From the project folder on the Mac:

```sh
scp server.py static/index.html static/app.js static/style.css static/bottomland-camo.svg static/nordic-stone.svg dashboard-deploy@192.0.2.10:/tmp/
ssh -t dashboard-deploy@192.0.2.10 'sudo install -o root -g root -m 0644 /tmp/server.py /opt/hearth/server.py && sudo install -o root -g root -m 0644 /tmp/index.html /opt/hearth/static/index.html && sudo install -o root -g root -m 0644 /tmp/app.js /opt/hearth/static/app.js && sudo install -o root -g root -m 0644 /tmp/style.css /opt/hearth/static/style.css && sudo install -o root -g root -m 0644 /tmp/bottomland-camo.svg /opt/hearth/static/bottomland-camo.svg && sudo install -o root -g root -m 0644 /tmp/nordic-stone.svg /opt/hearth/static/nordic-stone.svg && sudo systemctl restart hearth'
```

Then reload the dashboard in the browser. This updates code and styling without replacing `/var/lib/hearth`, where the database and Google token live.

## Google OAuth on a headless container

The OAuth client ID and secret can be configured later in `/etc/hearth/google-oauth.env` with mode `0600`, then restart the service:

```sh
nano /etc/hearth/google-oauth.env
chmod 600 /etc/hearth/google-oauth.env
systemctl restart hearth
```

Put `GOOGLE_CLIENT_ID=...` and `GOOGLE_CLIENT_SECRET=...` in that file. Keep the secret out of chat and Git.

Before the first authorization, copy the latest server code (which asks only for read-only access to calendars you own) to the container and restart Hearth. From the Mac Terminal:

```sh
scp $HOME/projects/home-dashboard/server.py dashboard-deploy@192.0.2.10:/home/dashboard-deploy/server.py
ssh -t dashboard-deploy@192.0.2.10 'sudo install -o root -g root -m 0644 /home/dashboard-deploy/server.py /opt/hearth/server.py && sudo systemctl restart hearth'
```

Because the OAuth client is a Desktop app, its callback returns to `127.0.0.1` on the browser's computer. To complete authorization from the Mac, stop any local Hearth server using port 5000, then open a Mac Terminal and keep this tunnel running:

```sh
ssh -N -L 5000:127.0.0.1:5000 dashboard-deploy@192.0.2.10
```

In Safari on that Mac, open `http://127.0.0.1:5000`, connect Google Calendar in the settings, and approve the read-only access. The SSH tunnel carries that loopback callback to the container. Stop the tunnel with `Ctrl+C` after authorization. For normal dashboard use, open `http://192.0.2.10:5000` from devices on the home LAN. Never expose the dashboard to the public internet.
