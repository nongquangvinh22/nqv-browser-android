# Third-party notices

## AdblockAndroid

NQV Browser integrates **AdblockAndroid** by Edsuns:

- Source: https://github.com/Edsuns/AdblockAndroid
- Integration: `com.github.Edsuns.AdblockAndroid:ad-filter:1.0`
- License: GNU Lesser General Public License v2.1 (LGPL-2.1)
- The project's README states that its native C++ filter engine is based on Brave's ad-block project and adds Android WebView integration, cosmetic filtering, extended CSS rules, scriptlets, subscription management and background list installation.
- The complete LGPL-2.1 text is included at [licenses/AdblockAndroid-LICENSE.txt](licenses/AdblockAndroid-LICENSE.txt).

The dependency is consumed as a separate library; NQV Browser does not copy or rewrite the library's implementation. When distributing the app, retain this notice and the LGPL license. The library's corresponding source and any changes to it must remain available under the LGPL-2.1 terms. The library's own license, not the license of the NQV Browser application, governs that component.

## Filter subscriptions

Filter subscriptions are downloaded over HTTPS and stored by AdblockAndroid for offline use:

- EasyList: https://easylist.to/easylist/easylist.txt
- EasyPrivacy: https://easylist.to/easylist/easyprivacy.txt
- uBlock Origin filters: https://raw.githubusercontent.com/uBlockOrigin/uAssets/master/filters/filters.txt
- AdGuard Base: https://filters.adtidy.org/extension/chromium/filters/2.txt
- AdGuard Tracking Protection: https://filters.adtidy.org/extension/chromium/filters/3.txt

Filter lists are third-party data and may carry their own attribution and usage terms. Their update availability and effectiveness depend on the upstream maintainers.

## YouTube page assistant

The YouTube-specific DOM assistant in NQV Browser is an independent implementation intended to hide known ad overlay elements, activate visible skip controls, and reduce time spent on ad segments. It is not copied from VIn-Android or Prosto. YouTube may change its markup and delivery behavior; the browser does not guarantee that every ad will be skipped.

## Projects reviewed but not copied

- [Prosto](https://github.com/Supscott/Prosto) was reviewed for browser architecture and tab-dock design. Its repository identifies its license as GPL-3.0. No Prosto application source was copied into NQV Browser.
- [VIn-Android](https://github.com/Vinrawa/VIn-Android) was reviewed for the general idea of a YouTube page-level ad assistant. No source file was copied.

## NQV Browser

NQV Browser application code is maintained in this repository. **© Nông Quang Vinh**.
