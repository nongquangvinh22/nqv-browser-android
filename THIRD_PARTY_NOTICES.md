# Third-party notices — NQV Browser 1.3.0

## Brave adblock-rust JNI wrapper

- Dependency: `io.github.mlm-games:adblock:0.1.3`
- Wrapper source: https://github.com/mlm-games/adblock-rs-kt-wrapper
- Upstream engine: https://github.com/brave/adblock-rust
- Engine: Brave adblock-rust 0.13.x, called through Kotlin/JNI.
- Wrapper license: Mozilla Public License 2.0 (MPL-2.0); see [LICENSES/MPL-2.0.txt](LICENSES/MPL-2.0.txt).
- The published AAR supplies prebuilt Android native libraries. Build uses JDK 21.
- The wrapper's `adblock/resources.json` scriptlet/redirect resource asset is packaged and loaded by NQV Browser. The asset is licensed GPL-3.0; see [LICENSES/GPL-3.0.txt](LICENSES/GPL-3.0.txt).
- NQV Browser does not copy GPL-3.0 application source from other browser projects. The YouTube page helper in NQV is project-owned code.

MPL-2.0 wrapper source and notices: https://github.com/mlm-games/adblock-rs-kt-wrapper

## Filter subscriptions

Filter lists are downloaded from their publishers over HTTPS and cached privately on-device. Their text contents are not copied into the repository or bundled into the APK.

| Subscription | URL | Publisher/source |
|---|---|---|
| EasyList | https://easylist.to/easylist/easylist.txt | https://github.com/easylist/easylist |
| EasyPrivacy | https://easylist.to/easylist/easyprivacy.txt | https://github.com/easylist/easylist |
| uBlock Origin filters | https://raw.githubusercontent.com/uBlockOrigin/uAssets/master/filters/filters.txt | https://github.com/uBlockOrigin/uAssets |
| uBlock Origin privacy | https://raw.githubusercontent.com/uBlockOrigin/uAssets/master/filters/privacy.txt | https://github.com/uBlockOrigin/uAssets |
| AdGuard Base | https://filters.adtidy.org/extension/chromium/filters/2.txt | https://github.com/AdguardTeam/AdguardFilters |
| AdGuard Tracking Protection | https://filters.adtidy.org/extension/chromium/filters/3.txt | https://github.com/AdguardTeam/AdguardFilters |
| AdGuard Mobile Ads | https://filters.adtidy.org/extension/chromium/filters/11.txt | https://github.com/AdguardTeam/AdguardFilters |

Each filter list remains subject to its upstream publisher's notices and licensing terms. Consult the linked publisher policies before redistributing filter contents or modified lists.

## Repositories reviewed, not copied

- https://github.com/Supscott/Prosto — inspected for WebView/JNI architecture. The browser project is GPL-3.0; no application source was copied.
- https://github.com/Vinrawa/VIn-Android — inspected for the general concept of YouTube page assistance; no application source was copied.
- https://github.com/brave/adblock-rust — upstream engine reference.

## App attribution

NQV Browser application and branding: **© Nông Quang Vinh**.
