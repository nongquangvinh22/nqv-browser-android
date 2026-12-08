package vn.nongquangvinh.nqvbrowser

import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.util.Base64
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import org.json.JSONObject
import org.mlm.adblock.AdblockEngine
import org.mlm.adblock.BlockDecision
import org.mlm.adblock.RequestTypeMapper
import java.io.ByteArrayInputStream
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.nio.charset.Charset
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.util.concurrent.Executors

/**
 * Full Brave adblock-rust integration for normal and isolated private WebView profiles.
 * Filter subscriptions and engine resources are app data, not history or cookies.
 * JNI wrapper: mlm-games/adblock-rs-kt-wrapper, MPL-2.0.
 */
object NativeAdBlockManager {
    private const val PREFS = "nqv_browser"
    private const val LAST_UPDATE = "rust_filters_updated_at"
    private const val MAX_BYTES_PER_LIST = 32 * 1024 * 1024
    private const val USER_AGENT = "NQV-Browser/1.3.0 (Android; adblock filter updater)"

    private data class Source(val name: String, val url: String, val fileName: String)

    private val sources = listOf(
        Source("EasyList", "https://easylist.to/easylist/easylist.txt", "easylist.txt"),
        Source("EasyPrivacy", "https://easylist.to/easylist/easyprivacy.txt", "easyprivacy.txt"),
        Source("uBlock Origin · Filters", "https://raw.githubusercontent.com/uBlockOrigin/uAssets/master/filters/filters.txt", "ublock-filters.txt"),
        Source("uBlock Origin · Privacy", "https://raw.githubusercontent.com/uBlockOrigin/uAssets/master/filters/privacy.txt", "ublock-privacy.txt"),
        Source("AdGuard Base", "https://filters.adtidy.org/extension/chromium/filters/2.txt", "adguard-base.txt"),
        Source("AdGuard Tracking Protection", "https://filters.adtidy.org/extension/chromium/filters/3.txt", "adguard-tracking.txt"),
        Source("AdGuard Mobile Ads", "https://filters.adtidy.org/extension/chromium/filters/11.txt", "adguard-mobile.txt")
    )

    private val builtInRules = listOf(
        "||doubleclick.net^",
        "||googlesyndication.com^",
        "||googleadservices.com^",
        "||adservice.google.com^",
        "||googletagservices.com^",
        "||adnxs.com^",
        "||taboola.com^",
        "||outbrain.com^",
        "||criteo.com^",
        "||pubmatic.com^",
        "||rubiconproject.com^",
        "||openx.net^",
        "||amazon-adsystem.com^",
        "||scorecardresearch.com^",
        "||quantserve.com^",
        "||adform.net^",
        "||ads-twitter.com^",
        "||connect.facebook.net/*/tr^$script,third-party"
    )

    private val lock = Any()
    private val executor = Executors.newSingleThreadExecutor()
    @Volatile private var engine: AdblockEngine? = null
    @Volatile private var installedRuleLines: Int = 0

    fun initialize(context: Context) {
        if (engine != null) return
        synchronized(lock) {
            if (engine != null) return
            runCatching {
                val created = AdblockEngine.create()
                loadCachedRules(context.applicationContext, created)
                loadBundledResources(context, created)
                engine = created
                android.util.Log.i("NQV-AdBlock", "Brave adblock-rust ready; rules=" + installedRuleLines)
            }.onFailure {
                android.util.Log.e("NQV-AdBlock", "Could not initialize Brave adblock-rust", it)
            }
        }
    }

    private fun loadBundledResources(context: Context, target: AdblockEngine) {
        runCatching {
            val json = context.assets.open("adblock/resources.json")
                .bufferedReader(Charsets.UTF_8).use { it.readText() }
            check(target.loadResources(json)) { "Rust engine rejected bundled scriptlet resources." }
        }.onFailure {
            android.util.Log.w("NQV-AdBlock", "Could not load Rust scriptlet resources", it)
        }
    }

    private fun filterDirectory(context: Context) = File(context.filesDir, "adblock-filters")

    private fun loadCachedRules(context: Context, target: AdblockEngine) {
        val directory = filterDirectory(context)
        val downloaded = sources.mapNotNull { source ->
            File(directory, source.fileName).takeIf { it.isFile && it.length() > 0L }
                ?.let { file -> runCatching { file.readText(Charsets.UTF_8) }.getOrNull() }
        }
        val rulesText = (builtInRules + downloaded.joinToString("\n")).joinToString("\n")
        val loaded = target.loadFilterList(rulesText)
        installedRuleLines = if (loaded) {
            rulesText.lineSequence().count {
                val line = it.trim()
                line.isNotEmpty() && !line.startsWith("!") && !line.startsWith("[")
            }
        } else 0
    }

    fun checkRequest(
        context: Context,
        request: WebResourceRequest,
        pageUrl: String
    ): BlockDecision? {
        var active = engine
        if (active == null) {
            initialize(context.applicationContext)
            active = engine
        }
        val current = active ?: return null
        return runCatching {
            val accept = request.requestHeaders.entries.firstOrNull {
                it.key.equals("Accept", ignoreCase = true)
            }?.value
            val type = RequestTypeMapper.from(request.url, accept)
            current.checkNetworkRequest(
                request.url.toString(),
                pageUrl.ifBlank { request.url.toString() },
                type
            )
        }.onFailure {
            android.util.Log.w("NQV-AdBlock", "Rust request check failed; Kotlin fallback will be used", it)
        }.getOrNull()
    }

    /**
     * Applies the full Rust decision. data: redirects are served locally,
     * rewritten URLs are returned as HTTP redirects, and ordinary matches are blocked.
     */
    fun createBlockedResponse(decision: BlockDecision): WebResourceResponse {
        val redirect = decision.redirect
        if (!redirect.isNullOrBlank()) {
            createDataResponse(redirect)?.let { return it }
            return createRedirectResponse(redirect)
        }
        val rewritten = decision.rewrittenUrl
        if (!rewritten.isNullOrBlank()) return createRedirectResponse(rewritten)
        return WebResourceResponse(
            "text/plain", "UTF-8", 204, "No Content",
            emptyMap(), ByteArrayInputStream(ByteArray(0))
        )
    }

    private fun createRedirectResponse(location: String): WebResourceResponse {
        return WebResourceResponse(
            "text/plain", "UTF-8", 302, "Found",
            mapOf("Location" to location, "Cache-Control" to "no-store"),
            ByteArrayInputStream(ByteArray(0))
        )
    }

    private fun createDataResponse(dataUrl: String): WebResourceResponse? {
        if (!dataUrl.startsWith("data:", ignoreCase = true)) return null
        return runCatching {
            val comma = dataUrl.indexOf(',')
            require(comma > 4)
            val metadata = dataUrl.substring(5, comma)
            val payload = dataUrl.substring(comma + 1)
            val mime = metadata.substringBefore(';').ifBlank { "text/plain" }
            val charsetName = Regex("charset=([^;]+)", RegexOption.IGNORE_CASE)
                .find(metadata)?.groupValues?.get(1) ?: "UTF-8"
            val bytes = if (metadata.contains(";base64", ignoreCase = true)) {
                Base64.decode(payload, Base64.DEFAULT)
            } else {
                Uri.decode(payload).toByteArray(Charset.forName(charsetName))
            }
            WebResourceResponse(mime, charsetName, ByteArrayInputStream(bytes))
        }.getOrNull()
    }

    fun performScript(context: Context, webView: WebView?, pageUrl: String?) {
        if (webView == null || pageUrl.isNullOrBlank()) return
        var active = engine
        if (active == null) {
            initialize(context.applicationContext)
            active = engine
        }
        val current = active ?: return
        val cosmetic = runCatching { current.cosmeticResources(pageUrl) }.getOrNull() ?: return
        val css = cosmetic.css()
        val scriptlets = cosmetic.js
        if (css.isBlank() && scriptlets.isBlank()) return

        val injection = buildString {
            if (css.isNotBlank()) {
                append("(function(){try{")
                append("var id='__nqv_rust_cosmetics';")
                append("var s=document.getElementById(id);")
                append("if(!s){s=document.createElement('style');s.id=id;(document.head||document.documentElement).appendChild(s);}")
                append("s.textContent=")
                append(JSONObject.quote(css))
                append(";")
                append("}catch(e){}})();")
            }
            if (scriptlets.isNotBlank()) {
                append("\n")
                append(scriptlets)
            }
        }
        webView.evaluateJavascript(injection, null)
    }

    fun setEnabled(context: Context, enabled: Boolean) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putBoolean("adblock_enabled", enabled).apply()
    }

    fun ruleCount(context: Context): Int {
        if (engine == null) initialize(context.applicationContext)
        return installedRuleLines
    }

    fun refresh(context: Context, callback: (String) -> Unit) {
        val appContext = context.applicationContext
        executor.execute {
            val result = runCatching { refreshBlocking(appContext) }
            val message = result.fold(
                onSuccess = { updated ->
                    if (updated) {
                        "Đã cập nhật " + sources.size + " danh sách lọc qua Brave adblock-rust; " +
                            installedRuleLines + " dòng quy tắc được nạp."
                    } else {
                        "Không có nguồn mới để cập nhật. Danh sách đã lưu vẫn tiếp tục hoạt động."
                    }
                },
                onFailure = { "Cập nhật bộ lọc thất bại: " + (it.message ?: "lỗi mạng") }
            )
            Handler(Looper.getMainLooper()).post { callback(message) }
        }
    }

    fun refreshFromWorker(context: Context): Boolean {
        return runCatching {
            refreshBlocking(context.applicationContext) || hasCachedFilters(context)
        }.getOrDefault(false)
    }

    private fun refreshBlocking(context: Context): Boolean {
        val directory = filterDirectory(context)
        if (!directory.exists() && !directory.mkdirs()) {
            throw IllegalStateException("Không tạo được thư mục bộ lọc.")
        }
        var updatedCount = 0
        var lastError: Exception? = null

        for (source in sources) {
            val target = File(directory, source.fileName)
            val temporary = File(directory, source.fileName + ".download")
            var connection: HttpURLConnection? = null
            try {
                connection = URL(source.url).openConnection() as HttpURLConnection
                connection.connectTimeout = 15000
                connection.readTimeout = 30000
                connection.instanceFollowRedirects = true
                connection.requestMethod = "GET"
                connection.setRequestProperty("User-Agent", USER_AGENT)
                connection.setRequestProperty("Accept", "text/plain,*/*;q=0.8")
                require(connection.responseCode in 200..299) {
                    "HTTP " + connection.responseCode + " khi tải " + source.name
                }
                connection.inputStream.use { input ->
                    temporary.outputStream().buffered().use { output ->
                        val buffer = ByteArray(32768)
                        var total = 0
                        while (true) {
                            val count = input.read(buffer)
                            if (count < 0) break
                            total += count
                            require(total <= MAX_BYTES_PER_LIST) {
                                "Danh sách " + source.name + " vượt giới hạn 32 MiB."
                            }
                            output.write(buffer, 0, count)
                        }
                    }
                }
                val validRules = temporary.useLines { lines ->
                    lines.count { raw ->
                        val line = raw.trim()
                        line.isNotEmpty() && !line.startsWith("!") &&
                            !line.startsWith("[") && !line.startsWith("<")
                    }
                }
                require(validRules >= 30) {
                    "Nguồn " + source.name + " không trả về danh sách lọc hợp lệ."
                }
                try {
                    Files.move(
                        temporary.toPath(), target.toPath(),
                        StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE
                    )
                } catch (_: Exception) {
                    Files.move(
                        temporary.toPath(), target.toPath(),
                        StandardCopyOption.REPLACE_EXISTING
                    )
                }
                updatedCount++
            } catch (error: Exception) {
                temporary.delete()
                lastError = error
                android.util.Log.w("NQV-AdBlock", "Could not refresh " + source.name, error)
            } finally {
                connection?.disconnect()
            }
        }

        if (updatedCount > 0) {
            synchronized(lock) {
                var active = engine
                if (active == null) {
                    active = AdblockEngine.create()
                    engine = active
                }
                loadCachedRules(context, active)
                loadBundledResources(context, active)
            }
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                .edit().putLong(LAST_UPDATE, System.currentTimeMillis()).apply()
            return true
        }

        if (!hasCachedFilters(context)) {
            throw lastError ?: IllegalStateException("Chưa có danh sách lọc được lưu.")
        }
        return false
    }

    private fun hasCachedFilters(context: Context): Boolean {
        val directory = filterDirectory(context)
        return sources.any { source ->
            File(directory, source.fileName).let { it.isFile && it.length() > 0L }
        }
    }
}
