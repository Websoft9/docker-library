# Codeserver

[LinuxServer code-server image](https://hub.docker.com/r/linuxserver/code-server)

## FAQ

#### Install Node.js

```
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt-get install -y nodejs
sudo npm install --global yarn
```
Install Yarn through npm for this setup, not through apt.


#### Open a Development Preview

- Bind the preview port in Compose and start the app on that port, for example `npm run start -- --host 0.0.0.0 --port 3002`.
- Alternatively, route the preview port through the Websoft9 Gateway without publishing it on the host.

#### Switch to Root in the Terminal
```
sudo su
```