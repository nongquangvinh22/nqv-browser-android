# Third-party notices — NQV Browser 2.0.3

## adblock-rust JNI wrapper

- Dependency: `io.github.mlm-games:adblock:0.1.3`
- Wrapper source: https://github.com/mlm-games/adblock-rs-kt-wrapper
- Upstream engine: https://github.com/brave/adblock-rust
- Engine: adblock-rust 0.13.2, called through Kotlin/JNI; upstream source: https://github.com/brave/adblock-rust.
- Wrapper license: Mozilla Public License 2.0 (MPL-2.0); see [LICENSES/MPL-2.0.txt](LICENSES/MPL-2.0.txt).
- The published AAR supplies prebuilt Android native libraries. Build uses JDK 21.
- The published AAR contains an upstream `assets/adblock/resources.json` with GPL-3.0 scriptlet/redirect data. NQV Browser deliberately does **not** redistribute that payload: `app/src/main/assets/adblock/resources.json` overlays it with the project-owned empty JSON Resource array `[]`, and CI inspects the built APK to enforce the exact two-byte asset.
- The native adblock-rust network engine, downloaded filter subscriptions, and CSS selector rules remain active. Resource-dependent `+js(...)` scriptlets and `$redirect` replacements are intentionally not bundled; this is the explicit trade-off to exclude the GPL resource pack.
- NQV Browser does not copy GPL-3.0 application source from other browser projects. The YouTube page helper in NQV is project-owned code.

MPL-2.0 wrapper source and notices: https://github.com/mlm-games/adblock-rs-kt-wrapper

## Configured filter subscription

Only the following subscription is configured in NQV Browser 2.0.3. The app downloads it over HTTPS and caches it privately on the device; its list text is not bundled in the APK.

| Subscription | URL | License / source |
|---|---|---|
| 1Hosts Lite | https://raw.githubusercontent.com/badmojr/1Hosts/master/Lite/adblock.txt | MPL-2.0 · https://github.com/badmojr/1Hosts |

At refresh time the app checks the publisher header (`! Title: 1Hosts (Lite)`), requires supported network rules, limits the download to 6 MiB and rejects unexpected content before cache replacement. Legacy EasyList, EasyPrivacy, uBlock Origin and AdGuard cache files are deleted during migration and are not refreshed.

These previously evaluated subscriptions are deliberately **not configured** because their license terms are outside the project's allowed list:

- EasyList / EasyPrivacy — GPL-3.0-or-later OR CC BY-SA-3.0: https://github.com/easylist/easylist
- uBlock Origin `uAssets` — GPL-3.0: https://github.com/uBlockOrigin/uAssets
- AdGuard filter lists — GPL-3.0: https://github.com/AdguardTeam/AdguardFilters

The engine's built-in NQV network rules remain available before the first successful 1Hosts refresh. 1Hosts Lite provides host/network blocking; this does not imply support for every advanced scriptlet, redirect or cosmetic rule syntax.

## Repositories reviewed, not copied

- https://github.com/Supscott/Prosto — inspected for WebView/JNI architecture. The browser project is GPL-3.0; no application source was copied.
- https://github.com/Vinrawa/VIn-Android — inspected for the general concept of YouTube page assistance; no application source was copied.
- https://github.com/brave/adblock-rust — upstream engine reference.


## Liquid Glass touch UI dependencies and references · NQV Browser 2.0.3

### Dependencies integrated in the application

- **QWEA0 Liquid-Glass-Android v2.0.11** — MIT. View-native LiquidGlassView is used only for a bounded number of Android 13+ primary controls. NQV configures the AGSL lens for touch-driven refraction/press depth and edge reflection, while disabling continuous backdrop blur, chromatic-aberration processing and idle sensor sampling for this control layer. License copy: [LICENSES/QWEA0-Liquid-Glass-Android-MIT.txt](LICENSES/QWEA0-Liquid-Glass-Android-MIT.txt). Upstream: https://github.com/QWEA0/Liquid-Glass-Android
- **AndroidX DynamicAnimation 1.0.0** — Apache-2.0. Used by NQV's lightweight Android 10–12 press-scale spring fallback. License copy: [LICENSES/Apache-2.0.txt](LICENSES/Apache-2.0.txt). Upstream: https://developer.android.com/jetpack/androidx/releases/dynamicanimation

### Projects reviewed, not packaged and no source copied

| Project | License | Decision |
|---|---|---|
| https://github.com/styropyr0/Prismal | MIT | Studied its spring, press-scale and radial-glow interaction patterns; NQV touch fallback is project-authored. |
| https://github.com/Dimezis/BlurView | Apache-2.0 | Reviewed; not included because a second continuous backdrop-capture/blur pipeline would duplicate work and risk WebView scrolling performance. |
| https://github.com/material-components/material-components-android | Apache-2.0 | View layout/component patterns reviewed; not included as a dependency. |
| https://github.com/google/material-design-icons | Apache-2.0 | Symbol source reviewed; no icon font or asset pack copied into the APK. |
| https://github.com/lucide-icons/lucide | ISC | Icon set reviewed; not included as a dependency or copied asset pack. |
| https://github.com/phosphor-icons/core | MIT | Icon set reviewed; not included as a dependency or copied asset pack. |
| https://github.com/nikdelvin/liquid-glass | MIT | CSS/SVG liquid-glass technique reviewed; the NQV home-page pointer glow is independently authored, with no source copied. |

The WebView home and floating video controls use NQV-authored CSS pointer-position highlights and short transform transitions. The native helper uses Android system haptic feedback, which respects system touch-feedback settings. The existing WebView player, service, MediaSession, adblock engine, downloads and private-profile logic remain separate from the visual effect.


## Explicit proprietary dependency exception — Google ML Kit

NQV Browser 2.0.3 intentionally retains the following Google ML Kit runtime dependencies for the existing on-device page-translation feature:

- **Google ML Kit Translate 17.0.3** — `com.google.mlkit:translate:17.0.3`.
- **Google ML Kit Language ID 17.0.6** — `com.google.mlkit:language-id:17.0.6`.

**License classification:** these are Google-provided proprietary SDK components governed by the Google SDK License Agreement and the ML Kit Terms of Service. NQV does not represent these SDK binaries or their model files as MIT, BSD, Apache-2.0, MPL-2.0, ISC, or other open-source licensed software. The Apache-2.0 license shown on some Google ML Kit sample repositories applies to those sample source files; it must not be mistaken for a license grant covering the ML Kit SDK binaries/models.

**Project exception and consequence:** these two dependencies are an explicitly approved proprietary-runtime exception to the project's preferred permissive/open-source dependency set. Accordingly, the APK is not 100% free/open-source software (FOSS); do not claim full-FOSS compliance while these dependencies remain. NQV's integration and browser UI code are maintained in this repository; NQV does not republish Google's SDK binaries or ML Kit model files as source.

**Runtime and privacy trade-off:** translation models are downloaded on demand, so first use requires internet and additional local storage. Translation inference is performed on-device; page text and translated content are not sent to Google servers for translation. The Google Android data-disclosure page says ML Kit collects device information (manufacturer, model, OS version/build and available ML accelerators), app information (package and version), device/per-installation identifiers, performance/latency metrics, API configuration, input/output size, feature version, event types and error codes. Language ID additionally collects identified languages. Translate collects configured source/destination languages and uses Firebase Remote Config and Firebase Installations for remote-configuration diagnostics. Google says this collected data is encrypted in transit over HTTPS and is not shared with third parties. SDK connectivity for model/remote configuration and telemetry remains a data-processing exception even though translation itself is local.

**Mandatory Google Translate attribution:** Google’s ML Kit on-device translation usage guidelines explicitly incorporate the Cloud Translation API attribution requirements as applicable to applications. NQV labels the triggering action “Dịch bằng Google Translate” and displays a linked “Powered by Google Translate” text-attribution badge on the translated WebView until the user restores the original page. The About/help and third-party notice disclose this use and link to Google Translate. The app includes the Google-provided translation disclaimer below. Removing these SDKs would require replacing the current local translation runtime and revalidating page extraction, language identification, translation, DOM restoration, storage, performance and offline behavior.

Official terms:
- Google SDK License Agreement: https://developer.android.com/studio/terms
- ML Kit Terms and Privacy: https://developers.google.com/ml-kit/terms
- ML Kit Android data disclosure: https://developers.google.com/ml-kit/android-data-disclosure
- On-device translation usage guidelines and attribution: https://developers.google.com/ml-kit/language/translation/translation-terms
- Google Translate attribution requirements: https://docs.cloud.google.com/translate/attribution
- Google Translate: https://translate.google.com/

This is a deliberate, visible exception—not an assertion that the dependency is open source. Reassess it before any future claim that the entire APK contains only MIT/BSD/Apache/MPL/ISC-licensed software.

Google Translate disclaimer made available in-app:
> THIS SERVICE MAY CONTAIN TRANSLATIONS POWERED BY GOOGLE. GOOGLE DISCLAIMS ALL WARRANTIES RELATED TO THE TRANSLATIONS, EXPRESS OR IMPLIED, INCLUDING ANY WARRANTIES OF ACCURACY, RELIABILITY, AND ANY IMPLIED WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.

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
