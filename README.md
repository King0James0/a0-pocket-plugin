# A0 Pocket plugin for Agent Zero

The server side of **A0 Pocket**, an unofficial native phone app for [Agent Zero](https://github.com/agent0ai/agent-zero). Install this plugin in Agent Zero, pair your phone once, and the app can talk to your Agent Zero over HTTPS. The app needs this plugin; the plugin does nothing without the app.

A0 Pocket is not made by the Agent Zero team.

## Support

If this plugin is useful to you, you can support the developer.

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-ffdd00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/king0james0) [![Solana](https://img.shields.io/badge/Solana-9945FF?style=for-the-badge&logo=solana&logoColor=white)](https://solscan.io/account/2ZJ2yA6NhM5usgdFRGWw89Z32fzw7Xgga3Eo56jQQiN6) [![Ethereum](https://img.shields.io/badge/Ethereum-3C3C3D?style=for-the-badge&logo=ethereum&logoColor=white)](https://etherscan.io/address/0xfF61681F907fA8DB39C1d23cbdbE89D24A94De17) [![Bitcoin](https://img.shields.io/badge/Bitcoin-F7931A?style=for-the-badge&logo=bitcoin&logoColor=white)](https://mempool.space/address/bc1qyr6x7kmxpy6ke0xutkxg90f30658fnr39h0d7r)

## What it does

This plugin is not the `mobile_apps` plugin. That plugin offers downloads of a different phone app. This plugin offers no app download: it is the server side of the A0 Pocket Android app.

- Answers the A0 Pocket app on its own routes under `/api/plugins/a0_pocket/v1/`. The routes, their inputs and their answers are in [CONTRACT.md](CONTRACT.md).
- Tells an app that is too old or too new for it, in one plain sentence that says what to update.

## Requirements

- Agent Zero 2.16 or newer.
- An `https://` address for your Agent Zero that your phone can reach. The app refuses plain `http://`.

## Install

Use any of Agent Zero's install methods (the Plugin Hub, a GitHub repo URL, or the plugin ZIP from this repo's Releases), then make sure the plugin is enabled in the **Plugins** list.

## Your data

Paired phones, their what-is-new lists and uploaded files live in `usr/a0_pocket/`, outside the plugin's own folder. Removing the plugin keeps them, so an update (remove, then install) keeps every phone paired. To delete them when the plugin is removed, turn on **Delete my data when the plugin is removed** in the plugin's settings first.

## Configuration

| Key | Default | Meaning |
|---|---|---|
| `delete_data_on_uninstall` | `false` | Removing the plugin also deletes `usr/a0_pocket/`. |

## Uninstalling

Remove the plugin through the **Plugins** list, so its uninstall step runs.

## License

MIT — see [LICENSE](LICENSE).

## Citing

If you use this in your work, please cite it (use the **"Cite this repository"** button on GitHub, or):

```bibtex
@software{a0_pocket_plugin,
  title  = {a0-pocket-plugin: the Agent Zero server side of the A0 Pocket phone app},
  author = {{King0James0}},
  year   = {2026},
  url    = {https://github.com/King0James0/a0-pocket-plugin}
}
```
