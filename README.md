![GitHub License](https://img.shields.io/github/license/BMWfan/homeassistant-mail-and-packages-integration)
[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
![GitHub release (latest by date)](https://img.shields.io/github/v/release/BMWfan/homeassistant-mail-and-packages-integration)
![CI](https://github.com/BMWfan/homeassistant-mail-and-packages-integration/workflows/CI/badge.svg?branch=master)
![CodeQL](https://github.com/BMWfan/homeassistant-mail-and-packages-integration/workflows/CodeQL/badge.svg?branch=master)

![GitHub contributors](https://img.shields.io/github/contributors/BMWfan/homeassistant-mail-and-packages-integration)
![GitHub commit activity](https://img.shields.io/github/commit-activity/y/BMWfan/homeassistant-mail-and-packages-integration)
![GitHub last commit](https://img.shields.io/github/last-commit/BMWfan/homeassistant-mail-and-packages-integration/master)

## About Mail and Packages

The [Mail and Packages integration](https://github.com/BMWfan/homeassistant-mail-and-packages-integration) connects to your email account and creates sensors tracking mail and packages scheduled for delivery **today**. It counts in-transit and delivered packages per shipper, generates a rotating GIF of USPS Informed Delivery mail images, and keeps everything completely local — no external services involved.

## Credits

Huge contributions from [@firstof9](https://github.com/firstof9) moving the project forward and keeping it active!

<a href="https://www.buymeacoffee.com/Moralmunky" target="_blank"><img src="/docs/coffee.png" alt="Buy Us A Coffee" height="51px" width="217px" /></a>

## Features

- Per-shipper sensors for packages in transit, delivered, and exceptions
- USPS Informed Delivery — mail piece count and rotating GIF of today's mail images
- Camera entities per shipper with delivery images pulled directly from emails
- OAuth2 authentication support for Microsoft (Outlook/Exchange) and Google (Gmail)
- Email forwarding service support — match carrier emails via a forwarding header (e.g. SimpleLogin) or a per-carrier address list
- LLM vision grid image generation for use with AI-based automations
- All processing done locally on your Home Assistant instance — no data leaves your network

## How it works

From your Home Assistant instance, the integration connects via IMAP to the email account where your shipment notifications are sent. It checks the subject lines of today's emails from [supported shippers](https://github.com/moralmunky/Home-Assistant-Mail-And-Packages/wiki/Supported-Shipper-Requirements) against known delivery status language and counts matches. For USPS Informed Delivery emails it also downloads the mail piece images and combines them into a rotating GIF.

See the [wiki](https://github.com/moralmunky/Home-Assistant-Mail-And-Packages/wiki) for full details.

> **Note:** Emails cannot be deleted until the next day, but you can filter them into a dedicated folder and point the integration at that folder. Delivery images revert to the no-mail placeholder after the first scan past midnight, local time.

> **Privacy / Security:** All processing is done locally. No data is sent outside your Home Assistant instance. Files stored in the `www` folder are [publicly accessible](https://www.home-assistant.io/integrations/http/#hosting-files) by default — image filenames are randomised to reduce exposure. Two sensors are available for use in notifications:
> - `sensor.mail_image_system_path`
> - `sensor.mail_image_url` *(requires `External_URL` or `Internal_URL` to be set in HA general settings)*

## Installation

### HACS (recommended)

**Switching from the default HACS listing?** Back up Home Assistant first. Both repositories install into `custom_components/mail_and_packages`. Remove the upstream download in HACS **before** downloading the BMWfan fork. Keep the existing Home Assistant configuration entry under Devices & services. Uninstalling the old download afterwards can delete the new files.

1. Open **HACS → ⋮ → Custom repositories**.
2. Add `https://github.com/BMWfan/homeassistant-mail-and-packages-integration` as **Integration**.
3. Select **Mail and Packages** from BMWfan. If you use the [BMWfan dashboard card](https://github.com/BMWfan/homeassistant-mail-and-packages-card), choose integration version **0.6.0 or later**. The stable release `v0.5.4-test51` is too old for the card. If needed, enable prereleases for this repository and select a compatible build such as [v0.6.2-test89](https://github.com/BMWfan/homeassistant-mail-and-packages-integration/releases/tag/v0.6.2-test89) only if you accept prerelease risks.
4. Download the selected version and restart Home Assistant. Keep one HACS update source for this integration.

### Manual

Copy the `custom_components/mail_and_packages` folder into your Home Assistant `custom_components` directory and restart.

## Support & Documentation

| Resource | Link |
|---|---|
| Configuration & email settings | [Wiki](https://github.com/moralmunky/Home-Assistant-Mail-And-Packages/wiki/Configuration-and-Email-Settings) |
| Supported shippers & requirements | [Wiki](https://github.com/moralmunky/Home-Assistant-Mail-And-Packages/wiki/Supported-Shipper-Requirements) |
| Troubleshooting | [Wiki](https://github.com/moralmunky/Home-Assistant-Mail-And-Packages/wiki/Troubleshooting) |
| USPS Informed Delivery image | [Wiki](https://github.com/moralmunky/Home-Assistant-Mail-And-Packages/wiki/USPS-Informed-Delivery-Image) |
| Text summary templates | [Wiki](https://github.com/moralmunky/Home-Assistant-Mail-And-Packages/wiki/Mail-Summary-Message) |
| Notification examples | [Wiki](https://github.com/moralmunky/Home-Assistant-Mail-And-Packages/wiki/Notifications) |

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines and [DEVCONTAINER.md](DEVCONTAINER.md) for setting up a local development environment. All PRs and releases are based on the `dev` branch.
