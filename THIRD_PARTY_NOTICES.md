# Third-party notices — NQV Browser 1.3.0

## Brave adblock-rust JNI wrapper

- Dependency: `io.github.mlm-games:adblock:0.1.3`
- Wrapper source: https://github.com/mlm-games/adblock-rs-kt-wrapper
- Upstream engine: https://github.com/brave/adblock-rust
- Engine: Brave adblock-rust 0.13.x, called through Kotlin/JNI.
- Wrapper license: Mozilla Public License 2.0 (MPL-2.0); see [LICENSES/MPL-2.0.txt](LICENSES/MPL-2.0.txt).
- The published AAR supplies prebuilt Android native libraries. Build uses JDK 21.
- The published AAR contains an upstream `assets/adblock/resources.json` with GPL-3.0 scriptlet/redirect data. NQV Browser deliberately does **not** redistribute that payload: `app/src/main/assets/adblock/resources.json` overlays it with the project-owned empty JSON Resource array `[]`, and CI inspects the built APK to enforce the exact two-byte asset.
- The native adblock-rust network engine, downloaded filter subscriptions, and CSS selector rules remain active. Resource-dependent `+js(...)` scriptlets and `$redirect` replacements are intentionally not bundled; this is the explicit trade-off to exclude the GPL resource pack.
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


## Upstream projects evaluated for NQV Browser 2.0.3

| Project | License | Evaluation / integration decision |
|---|---|---|
| [AndroidX Media3](https://github.com/androidx/media) | Apache-2.0 | Official Android media/session implementation. Reviewed for MediaSessionService foreground lifecycle and notification behavior. NQV keeps the WebView/Chromium media pipeline as the player; replacing it with ExoPlayer would not keep an existing HTMLMediaElement alive and could introduce a second audio-focus owner. |
| [SiLu Browser](https://github.com/siluyla/silu.browser) | Apache-2.0 | Reviewed as a Kotlin + Android System WebView browser UI reference. No source files copied. |
| [SimpleMediaPlayer](https://github.com/RcuDev/SimpleMediaPlayer) | Apache-2.0 | Reviewed as a Media3 session/notification reference. No source files copied; its ExoPlayer pipeline is not interchangeable with WebView page audio. |
| [Solipsism Browser](https://github.com/Kenneth-Cho-InfoSec/Solipsism) | MPL-2.0 | Reviewed as a recently released Kotlin/WebView browser and UI architecture reference. No source files copied. |

NQV Browser 2.0.3 adds project-owned Google Suggest integration and browser/video UI changes. It does not vendor code from GPL-3.0 browser projects. Google Suggest is accessed over HTTPS at runtime; no Google client source is bundled.

The AAR's transitive GPL-3.0 resource asset is overridden by the project-owned empty array before packaging and is verified by Android CI. It is not present in the distributed APK.
