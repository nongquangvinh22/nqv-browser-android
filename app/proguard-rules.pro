# NQV Browser does not use reflection-based application models.
# Keep WebView JavaScript bridge-free; no broad keep rules are required.

# Keep JNI entry points used by the Brave adblock-rust wrapper.
-keep class org.mlm.adblock.** { *; }
