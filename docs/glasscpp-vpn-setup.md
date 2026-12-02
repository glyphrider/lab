# VPN setup for Jellyfin (Windows 11)

This connects your PC to Brian's home network over WireGuard so you can stream from Jellyfin.

You need an administrator account on the PC and the Jellyfin password, which Brian will send you separately. Your Jellyfin username is `glasscpp`.

Only traffic for `10.47.2.x` goes through the VPN; your normal browsing doesn't. While the VPN is on, some or all of your DNS lookups (the site names your PC looks up) may go through Brian's DNS servers.

## 1. Install WireGuard

1. Go to <https://www.wireguard.com/install/> and download the Windows installer.
2. Run it and approve the administrator prompt. The WireGuard window opens when it finishes.

## 2. Create the tunnel

1. Click the arrow next to **Add Tunnel** and choose **Add empty tunnel…**
2. In **Name**, enter any name that means something to you, such as `brian-jellyfin` (no spaces). It only appears on your PC.
3. WireGuard has already filled in a `PrivateKey` line. **Leave it as it is.** Put the remaining lines around it so the box looks like this:

   ```ini
   [Interface]
   PrivateKey = (keep the value WireGuard generated)
   Address = 10.47.12.4/32
   DNS = 10.47.2.5, 10.47.2.251, home.westbathdigital.com

   [Peer]
   PublicKey = qXuw1zEaYjmONqaumv1bkpSyhjqdLYmcbZ9FEapkj2Y=
   Endpoint = vpn.westbathdigital.com:51821
   AllowedIPs = 10.47.2.0/24
   PersistentKeepalive = 25
   ```

4. Click **Save**. Don't activate it yet.

## 3. Send Brian your public key

1. Select your tunnel in the list.
2. Copy the **Public key** in the **Interface** section. Don't send the one in the **Peer** section; that's Brian's.
3. Send it to Brian.

Never send the `PrivateKey` value, or a screenshot of the edit window, to anyone, including Brian.

**Wait for Brian to say your key has been added.** The VPN won't connect before then.

## 4. Connect

1. Select your tunnel and click **Activate**.
2. Under **Peer**, check that **Latest handshake** shows a recent time. "Active" alone doesn't mean you're connected.

## 5. Check the connection

Open PowerShell and run:

```powershell
nslookup jellyfin.home.westbathdigital.com 10.47.2.5
nslookup jellyfin.home.westbathdigital.com 10.47.2.251
Test-NetConnection 10.47.2.6 -Port 443
```

Both lookups should return `10.47.2.6`, and the last command should show `TcpTestSucceeded : True`. If only the `10.47.2.251` lookup fails, carry on and tell Brian.

## 6. Watch something

1. Open <https://jellyfin.home.westbathdigital.com> in a browser. There should be no certificate warning; if there is, stop and tell Brian.
2. Sign in as `glasscpp` with the password Brian sent you.
3. Change the password: open the user icon at the top right, choose **Profile**, and enter the current password and a new one.
4. Start a movie.
5. In the player, open the gear menu and set **Quality** to the highest option.
6. Open **Playback Info** from the same menu and note whether it says direct playing or transcoding.

For the speed test, play a large 4K file and watch your network graph in Task Manager (**Performance** tab). Skipping around makes it load more. Tell Brian:

- the title and quality you chose
- direct playing or transcoding
- the peak and typical receive speed
- any buffering, and when it happened
- your internet plan's download speed, and whether you're on Wi-Fi or a cable (cable is better)

## 7. Disconnect

Click **Deactivate** when you're done. To remove it for good, delete the tunnel, uninstall WireGuard, and tell Brian to remove your key.

## If something doesn't work

| Problem | Try |
| --- | --- |
| No handshake | Confirm with Brian that your key was added. Check the config against step 2. Try another network, such as a phone hotspot, since some networks block VPNs. |
| Handshake works, but the step 5 port test fails | Check `AllowedIPs`. If your own network also uses `10.47.2.x` addresses (check with `ipconfig`), tell Brian. |
| Port test works, but the site won't load by name | Check the `DNS` line. Turn off your browser's secure DNS (DNS over HTTPS) setting, then reactivate the tunnel. |
| Video buffers | Choose a lower quality, try a cable instead of Wi-Fi, and note what Playback Info says. |
| Handshake used to work and has stopped | Deactivate and activate again. If that doesn't help, ask Brian. |
